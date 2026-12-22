import type {
  ActionProb,
  PpoPrediction,
  WebMlpLayer,
  WebPpoModelJson,
} from "../types/coach";

interface DecodedLayer {
  inDim: number;
  outDim: number;
  activation: WebMlpLayer["activation"];
  weight: Float32Array;
  bias: Float32Array;
}

function base64ToUint8Array(b64: string): Uint8Array {
  const binary = atob(b64);
  const len = binary.length;
  const bytes = new Uint8Array(len);
  for (let i = 0; i < len; i++) {
    bytes[i] = binary.charCodeAt(i);
  }
  return bytes;
}

function halfToFloat(h: number): number {
  const s = (h & 0x8000) >> 15;
  const e = (h & 0x7c00) >> 10;
  const f = h & 0x03ff;

  if (e === 0) {
    return (s ? -1 : 1) * Math.pow(2, -14) * (f / 1024);
  }
  if (e === 0x1f) {
    return f ? NaN : (s ? -Infinity : Infinity);
  }
  return (s ? -1 : 1) * Math.pow(2, e - 15) * (1 + f / 1024);
}

function decodeWeights(b64: string, dtype: "float16" | "float32"): Float32Array {
  const bytes = base64ToUint8Array(b64);
  if (dtype === "float32") {
    return new Float32Array(bytes.buffer, bytes.byteOffset, bytes.byteLength / 4);
  }
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const count = bytes.byteLength / 2;
  const out = new Float32Array(count);
  for (let i = 0; i < count; i++) {
    out[i] = halfToFloat(view.getUint16(i * 2, true));
  }
  return out;
}

function decodeLayer(layer: WebMlpLayer, dtype: "float16" | "float32"): DecodedLayer {
  return {
    inDim: layer.in,
    outDim: layer.out,
    activation: layer.activation,
    weight: decodeWeights(layer.weight_b64, dtype),
    bias: decodeWeights(layer.bias_b64, dtype),
  };
}

function applyActivation(v: number, act: WebMlpLayer["activation"]): number {
  switch (act) {
    case "tanh":
      return Math.tanh(v);
    case "relu":
      return v > 0 ? v : 0;
    case "elu":
      return v > 0 ? v : Math.expm1(v);
    case "silu":
      return v / (1 + Math.exp(-v));
    case "leaky_relu":
      return v > 0 ? v : 0.01 * v;
    case "gelu":
      return 0.5 * v * (1 + Math.tanh(Math.sqrt(2 / Math.PI) * (v + 0.044715 * v * v * v)));
    case "none":
    default:
      return v;
  }
}

function forwardSequential(input: Float32Array, layers: DecodedLayer[]): Float32Array {
  let h = input;
  for (const layer of layers) {
    const out = new Float32Array(layer.outDim);
    const { inDim, outDim, weight, bias, activation } = layer;
    for (let o = 0; o < outDim; o++) {
      let sum = bias[o];
      const rowOffset = o * inDim;
      for (let i = 0; i < inDim; i++) {
        sum += weight[rowOffset + i] * h[i];
      }
      out[o] = applyActivation(sum, activation);
    }
    h = out;
  }
  return h;
}

export class WebPpoModel {
  readonly meta: WebPpoModelJson;
  private readonly sharedLayers: DecodedLayer[];
  private readonly policyLayers: DecodedLayer[];
  private readonly valueLayers: DecodedLayer[];

  constructor(json: WebPpoModelJson) {
    if (json.format !== "lol_stats_ppo_mlp_v1") {
      throw new Error(`Unsupported model format: ${String(json.format)}`);
    }
    this.meta = json;
    this.sharedLayers = json.shared_layers.map((l) => decodeLayer(l, json.dtype));
    this.policyLayers = json.policy_layers.map((l) => decodeLayer(l, json.dtype));
    this.valueLayers = json.value_layers.map((l) => decodeLayer(l, json.dtype));
  }

  predict(obs: Float32Array | number[], actionMask?: boolean[]): PpoPrediction {
    const t0 = performance.now();
    const x =
      obs instanceof Float32Array
        ? obs
        : Float32Array.from(obs);

    if (x.length !== this.meta.obs_dim) {
      throw new Error(
        `Observation dim mismatch: expected ${this.meta.obs_dim}, got ${x.length}`
      );
    }

    const shared =
      this.sharedLayers.length > 0 ? forwardSequential(x, this.sharedLayers) : x;
    const rawLogits = forwardSequential(shared, this.policyLayers);
    const valueOut = forwardSequential(shared, this.valueLayers);

    const n = rawLogits.length;
    const maskedLogits = new Array<number>(n);
    let maxLogit = -Infinity;

    for (let i = 0; i < n; i++) {
      const allowed = actionMask ? Boolean(actionMask[i]) : true;
      const val = allowed ? rawLogits[i] : -1e9;
      maskedLogits[i] = val;
      if (val > maxLogit) {
        maxLogit = val;
      }
    }

    const probs = new Array<number>(n);
    let sumExp = 0;
    for (let i = 0; i < n; i++) {
      const e = maskedLogits[i] <= -1e8 ? 0 : Math.exp(maskedLogits[i] - maxLogit);
      probs[i] = e;
      sumExp += e;
    }

    let bestAction = 0;
    let bestProb = -1;
    for (let i = 0; i < n; i++) {
      probs[i] = sumExp > 0 ? probs[i] / sumExp : 1 / n;
      if (probs[i] > bestProb) {
        bestProb = probs[i];
        bestAction = i;
      }
    }

    const names = this.meta.action_names;
    const topActions: ActionProb[] = probs
      .map((prob, action) => ({
        action,
        name: names[action] ?? `ACTION_${action}`,
        prob,
      }))
      .sort((a, b) => b.prob - a.prob)
      .slice(0, 5);

    const latencyMs = performance.now() - t0;

    return {
      action: bestAction,
      actionName: names[bestAction] ?? `ACTION_${bestAction}`,
      probs,
      logits: Array.from(rawLogits),
      value: valueOut[0] ?? 0,
      topActions,
      latencyMs,
    };
  }
}

export async function loadWebPpoModel(url: string): Promise<WebPpoModel> {
  const res = await fetch(url);
  if (!res.ok) {
    throw new Error(`モデル読み込みに失敗しました (${res.status}): ${url}`);
  }
  const json = (await res.json()) as WebPpoModelJson;
  return new WebPpoModel(json);
}
