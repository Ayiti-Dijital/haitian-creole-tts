import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import { Injectable, inject, signal } from '@angular/core';
import { Observable, firstValueFrom } from 'rxjs';

export interface Word {
  word: string;
  phones: string;
  /** The pronunciation comes from the exception list, not from the spelling rules. */
  corrected: boolean;
}

export interface Clip {
  name: string;
  text: string;
  /** A person approved exactly this text. */
  checked: boolean;
  words: Word[];
  status: 'missing' | 'ready' | 'problem' | 'changed';
  notes: string[];
  /** Changes with every new recording. */
  version: string;
}

export interface Trial {
  name: string;
  run: string;
  step: number;
  clip: string;
  text: string;
  verdict: '' | 'good' | 'wrong';
  note: string;
  /** Positions of the words that sound wrong. */
  words: number[];
}

/** One word on the page "Sons". A word that stands there twice has one answer. */
export interface SoundWord {
  word: string;
  phones: string;
  /** The name of the example in public/sounds/; empty for a word that the person added. */
  file: string;
  verdict: '' | 'good' | 'wrong';
  note: string;
  /** Changes with every new recording; empty without one. */
  version: string;
}

/** One sound of the alphabet (letter-…) or one spelling rule (rule-…) to check. */
export interface Sound {
  id: string;
  title: string;
  hint: string;
  words: SoundWord[];
}

export interface Training {
  name: string | null;
  step: number;
  steps: number | null;
  running: boolean;
  /** Asked to stop; it still saves. */
  stopping: boolean;
  /** What the training program says while it starts, or why it ended. */
  message: string;
  /** Step, mistakes on learned sentences, mistakes on new sentences. */
  points: [number, number, number | null][];
}

/** The sentences and AI trials, loaded from and saved to voice/studio.py on this computer. */
@Injectable({ providedIn: 'root' })
export class Store {
  private readonly http = inject(HttpClient);

  readonly clips = signal<Clip[] | null>(null);
  readonly trials = signal<Trial[] | null>(null);
  readonly sounds = signal<Sound[] | null>(null);
  readonly training = signal<Training | null>(null);
  readonly error = signal('');

  loadClips(): Promise<boolean> {
    return this.run(this.http.get<Clip[]>('/api/clips'), this.clips);
  }

  loadTrials(): Promise<boolean> {
    return this.run(this.http.get<Trial[]>('/api/trials'), this.trials);
  }

  loadTraining(): Promise<boolean> {
    return this.run(this.http.get<Training>('/api/training'), this.training);
  }

  loadSounds(): Promise<boolean> {
    return this.run(this.http.get<Sound[]>('/api/sounds'), this.sounds);
  }

  /** Add a similar word to a sound, or take an added one away. */
  addWord(sound: string, word: string, remove = false): Promise<boolean> {
    return this.run(this.http.post<Sound[]>('/api/sounds', { sound, word, remove }), this.sounds);
  }

  judgeWord(word: string, change: Partial<Pick<SoundWord, 'verdict' | 'note'>>): Promise<boolean> {
    return this.run(this.http.put<Sound[]>(this.soundPath(word), change), this.sounds);
  }

  recordWord(word: string, wav: Blob): Promise<boolean> {
    return this.run(this.http.put<Sound[]>(`${this.soundPath(word)}/recording`, wav), this.sounds);
  }

  soundPath(word: string): string {
    return `/api/sounds/${encodeURIComponent(word)}`;
  }

  train(on: boolean): Promise<boolean> {
    const url = `/api/training/${on ? 'start' : 'stop'}`;
    return this.run(this.http.post<Training>(url, {}), this.training);
  }

  add(text: string): Promise<boolean> {
    return this.run(this.http.post<Clip[]>('/api/clips', { text }), this.clips);
  }

  edit(name: string, text: string, checked: boolean): Promise<boolean> {
    return this.run(this.http.put<Clip[]>(this.path(name), { text, checked }), this.clips);
  }

  pronounce(word: string, phones: string): Promise<boolean> {
    return this.run(this.http.put<Clip[]>('/api/words', { word, phones }), this.clips);
  }

  /** `text` is what the person read, so that a later correction is noticed. */
  record(name: string, wav: Blob, text: string): Promise<boolean> {
    const headers = { 'X-Text': encodeURIComponent(text) };
    return this.run(
      this.http.put<Clip[]>(`${this.path(name)}/recording`, wav, { headers }),
      this.clips,
    );
  }

  keepRecording(name: string): Promise<boolean> {
    return this.run(this.http.put<Clip[]>(`${this.path(name)}/keep`, {}), this.clips);
  }

  judge(name: string, words: number[], note: string): Promise<boolean> {
    const url = `/api/trials/${encodeURIComponent(name)}`;
    const verdict = words.length || note ? 'wrong' : 'good';
    return this.run(this.http.put<Trial[]>(url, { verdict, note, words }), this.trials);
  }

  path(name: string): string {
    return `/api/clips/${encodeURIComponent(name)}`;
  }

  /** Every answer is the whole new list; returns false when saving failed. */
  private async run<T>(request: Observable<T>, target: { set(value: T): void }): Promise<boolean> {
    try {
      target.set(await firstValueFrom(request));
      this.error.set('');
      return true;
    } catch (error) {
      const message = error instanceof HttpErrorResponse && error.error?.error;
      this.error.set(message || 'The studio program does not answer. Is it still running?');
      return false;
    }
  }
}
