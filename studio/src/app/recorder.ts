import { Injectable, signal } from '@angular/core';

/** 16-bit mono WAV, the format the training reads. */
export function encodeWav(samples: Float32Array, rate: number): Blob {
  const view = new DataView(new ArrayBuffer(44 + samples.length * 2));
  const text = (at: number, value: string) =>
    [...value].forEach((char, i) => view.setUint8(at + i, char.charCodeAt(0)));
  text(0, 'RIFF');
  view.setUint32(4, 36 + samples.length * 2, true);
  text(8, 'WAVEfmt ');
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true); // PCM
  view.setUint16(22, 1, true); // one channel
  view.setUint32(24, rate, true);
  view.setUint32(28, rate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  text(36, 'data');
  view.setUint32(40, samples.length * 2, true);
  samples.forEach((sample, i) =>
    view.setInt16(44 + i * 2, Math.max(-1, Math.min(1, sample)) * 32767, true),
  );
  return new Blob([view.buffer], { type: 'audio/wav' });
}

export const BARS = 60;

/** The loudest value in each of 60 equal parts of the recording. */
function shape(samples: Float32Array): number[] {
  const size = Math.max(1, Math.ceil(samples.length / BARS));
  return Array.from({ length: BARS }, (_, i) =>
    loudest(samples.subarray(i * size, (i + 1) * size)),
  );
}

function loudest(samples: Float32Array): number {
  return samples.reduce((top, sample) => Math.max(top, Math.abs(sample)), 0);
}

export interface Take {
  wav: Blob;
  seconds: number;
  /** The shape of the sound, for the picture. */
  bars: number[];
}

const WORKLET = `registerProcessor('recorder', class extends AudioWorkletProcessor {
  process([input]) {
    if (input[0]) this.port.postMessage(input[0].slice());
    return true;
  }
});`;

/** Records the microphone without compression and without the browser's voice filters. */
@Injectable({ providedIn: 'root' })
export class Recorder {
  /** The clip being recorded: only one at a time. */
  readonly active = signal<string | null>(null);
  /** The newest loudness values, each from 0 to 1. */
  readonly bars = signal<number[]>([]);

  private stream?: MediaStream;
  private context?: AudioContext;
  private pieces: Float32Array[] = [];

  async start(clip: string): Promise<void> {
    if (this.active()) return;
    this.active.set(clip);
    this.pieces = [];
    this.bars.set(Array(BARS).fill(0));
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          echoCancellation: false,
          noiseSuppression: false,
          autoGainControl: false,
        },
      });
      this.context = new AudioContext();
      const url = URL.createObjectURL(new Blob([WORKLET], { type: 'text/javascript' }));
      await this.context.audioWorklet.addModule(url);
      URL.revokeObjectURL(url);
      const node = new AudioWorkletNode(this.context, 'recorder');
      node.port.onmessage = ({ data }: MessageEvent<Float32Array>) => {
        this.pieces.push(data);
        if (this.pieces.length % 16 === 0) {
          this.bars.update((bars) => [...bars.slice(1), loudest(data)]);
        }
      };
      this.context.createMediaStreamSource(this.stream).connect(node);
    } catch (error) {
      await this.close();
      throw error;
    }
  }

  async stop(): Promise<Take> {
    const rate = this.context?.sampleRate ?? 48000;
    await this.close();
    const samples = new Float32Array(this.pieces.reduce((sum, piece) => sum + piece.length, 0));
    let at = 0;
    for (const piece of this.pieces) {
      samples.set(piece, at);
      at += piece.length;
    }
    return { wav: encodeWav(samples, rate), seconds: samples.length / rate, bars: shape(samples) };
  }

  private async close(): Promise<void> {
    this.stream?.getTracks().forEach((track) => track.stop());
    await this.context?.close();
    this.stream = this.context = undefined;
    this.active.set(null);
  }
}
