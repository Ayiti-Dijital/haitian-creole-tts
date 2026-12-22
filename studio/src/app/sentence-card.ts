import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  computed,
  inject,
  input,
  output,
  signal,
} from '@angular/core';
import { BARS, Recorder, Take } from './recorder';
import { Clip, Store, Word } from './store';

const SOUNDS = 'a e ɛ i o ɔ u ã ɛ̃ ɔ̃ ũ p b t d k ɡ f v s z ʃ ʒ m n ŋ l ɣ h w j ɥ'.split(' ');
const STATUS = {
  missing: 'Sit close to the microphone in a quiet room.',
  ready: 'This sentence is recorded.',
  problem: 'Please record it again.',
  changed: 'The text changed.',
};

/** One sentence: its text, its pronunciation and its recording. */
@Component({
  selector: 'wn-sentence-card',
  template: `
    <article [attr.aria-label]="clip().text">
      @if (editing()) {
        <form (submit)="$event.preventDefault(); saveText(text.value)">
          <textarea
            #text
            rows="2"
            aria-label="Sentence"
            maxlength="300"
            [value]="clip().text"
          ></textarea>
          <div class="row">
            <button class="main">Save text</button>
            <button type="button" (click)="editing.set(false)">Cancel</button>
          </div>
        </form>
      } @else {
        <h1>{{ clip().text }}</h1>
        @if (!recording() && !take()) {
          <div class="row">
            <button type="button" (click)="editing.set(true)">Correct the text</button>
            <button
              type="button"
              [attr.aria-pressed]="clip().checked"
              (click)="store.edit(clip().name, clip().text, !clip().checked)"
            >
              {{ clip().checked ? 'Text is correct ✓' : 'Text is correct' }}
            </button>
          </div>
        }
      }

      <div class="row">
        @for (word of clip().words; track $index) {
          <button
            type="button"
            class="word"
            [class.corrected]="word.corrected"
            [attr.aria-pressed]="open()?.word === word.word"
            [attr.aria-label]="'Pronunciation of ' + word.word"
            (click)="openWord(word)"
          >
            {{ word.word }}<small>{{ word.phones }}</small>
          </button>
        }
      </div>
      @if (open(); as word) {
        <div class="edit panel">
          <b>How does “{{ word.word }}” sound?</b>
          <input
            aria-label="Sounds, with a space between them"
            [value]="phones()"
            (input)="phones.set($any($event.target).value)"
          />
          <div class="row sounds">
            @for (sound of sounds; track sound) {
              <button type="button" (click)="addSound(sound)">{{ sound }}</button>
            }
          </div>
          <div class="row">
            <button
              type="button"
              class="main"
              [disabled]="!phones().trim()"
              (click)="saveWord(phones())"
            >
              Save for every sentence
            </button>
            @if (word.corrected) {
              <button type="button" (click)="saveWord('')">Back to the spelling rules</button>
            }
            <button type="button" (click)="open.set(null)">Cancel</button>
          </div>
        </div>
      }

      @if (clip().status === 'changed') {
        <div class="row">
          <span class="error">You changed the text after recording it.</span>
          <button type="button" (click)="store.keepRecording(clip().name)">
            The recording still fits
          </button>
        </div>
      } @else {
        @for (note of clip().notes; track note) {
          <p class="error">{{ note }}</p>
        }
      }

      <div class="panel">
        <div class="wave" [class.live]="recording()" aria-hidden="true">
          @for (bar of bars(); track $index) {
            <i [style.height.%]="6 + bar * 94"></i>
          }
        </div>
        @if (recording()) {
          <b role="status">{{
            tooLoud() ? 'Too loud, move back' : 'Recording… read the sentence aloud'
          }}</b>
          <button type="button" class="rec big" (click)="stop()">Stop</button>
        } @else if (take(); as take) {
          <b role="status">{{ take.seconds.toFixed(1) }} seconds. Listen before you keep it.</b>
          <audio #sound [src]="take.url"></audio>
          <div class="row">
            <button type="button" class="main big" [disabled]="busy()" (click)="keepTake()">
              Keep and go on
            </button>
            <button type="button" class="big" (click)="sound.play()">Listen</button>
            <button type="button" class="big" [disabled]="busy()" (click)="start()">
              Try again
            </button>
          </div>
        } @else {
          <b role="status">{{ status() }}</b>
          <div class="row">
            <button
              type="button"
              class="rec big"
              [disabled]="!!recorder.active() || editing()"
              (click)="start()"
            >
              {{ clip().status === 'missing' ? 'Record' : 'Record again' }}
            </button>
            @if (clip().status !== 'missing') {
              <audio #sound preload="none" [src]="saved()"></audio>
              <button type="button" class="big" (click)="sound.play()">Listen</button>
            }
          </div>
        }
      </div>
      @if (problem()) {
        <p class="error" role="alert">{{ problem() }}</p>
      }
    </article>
  `,
  styles: `
    article {
      display: grid;
      gap: 24px;
      justify-items: center;
      text-align: center;
    }
    .row {
      justify-content: center;
    }
    form,
    .edit,
    .panel {
      width: 100%;
      display: grid;
      gap: 18px;
      justify-items: center;
    }
    textarea {
      font-size: 24px;
      text-align: center;
    }
    .word {
      font-size: 19px;
      font-weight: 600;
      padding: 8px 16px;
    }
    .word small {
      display: block;
      color: var(--soft);
      font-size: 16px;
      font-weight: 400;
    }
    .word[aria-pressed='true'] small {
      color: #fff;
    }
    .corrected {
      border: 2px solid var(--gold);
    }
    .edit input {
      max-width: 420px;
      text-align: center;
      font-size: 20px;
    }
    .sounds button {
      min-width: 44px;
      padding: 4px;
      font-size: 18px;
    }
    p {
      margin: 0;
    }
    .wave {
      display: flex;
      gap: 5px;
      align-items: center;
      width: min(100%, 640px);
      height: 96px;
    }
    .wave i {
      flex: 1;
      border-radius: 3px;
      background: light-dark(#12246b, #9db4f5);
    }
    .wave.live i {
      background: #d21034;
    }
  `,
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class SentenceCard {
  readonly clip = input.required<Clip>();
  /** A new recording was saved. */
  readonly recorded = output<void>();

  protected readonly store = inject(Store);
  protected readonly recorder = inject(Recorder);
  protected readonly sounds = SOUNDS;

  protected readonly editing = signal(false);
  protected readonly open = signal<Word | null>(null);
  protected readonly phones = signal('');
  protected readonly busy = signal(false);
  protected readonly problem = signal('');
  /** A new recording that is not saved yet, with the text that was read. */
  protected readonly take = signal<(Take & { url: string; text: string }) | null>(null);

  protected readonly status = computed(() => STATUS[this.clip().status]);
  protected readonly recording = computed(() => this.recorder.active() === this.clip().name);
  protected readonly bars = computed(() =>
    this.recording() ? this.recorder.bars() : (this.take()?.bars ?? Array<number>(BARS).fill(0)),
  );
  protected readonly tooLoud = computed(() =>
    this.recorder
      .bars()
      .slice(-8)
      .some((b) => b > 0.95),
  );
  protected readonly saved = computed(
    () => `${this.store.path(this.clip().name)}/recording?v=${this.clip().version}`,
  );

  constructor() {
    inject(DestroyRef).onDestroy(() => {
      this.dropTake();
      if (this.recording()) void this.recorder.stop();
    });
  }

  protected async saveText(text: string): Promise<void> {
    if (await this.store.edit(this.clip().name, text, true)) this.editing.set(false);
  }

  protected openWord(word: Word): void {
    this.open.set(this.open()?.word === word.word ? null : word);
    this.phones.set(word.phones);
  }

  protected addSound(sound: string): void {
    this.phones.update((phones) => `${phones.trim()} ${sound}`.trim());
  }

  protected async saveWord(phones: string): Promise<void> {
    if (await this.store.pronounce(this.open()!.word, phones)) this.open.set(null);
  }

  protected async start(): Promise<void> {
    this.dropTake();
    this.problem.set('');
    try {
      await this.recorder.start(this.clip().name);
    } catch {
      this.problem.set('No microphone. Allow it for this page in your browser, then try again.');
    }
  }

  protected async stop(): Promise<void> {
    const text = this.clip().text;
    const take = await this.recorder.stop();
    this.take.set({ ...take, text, url: URL.createObjectURL(take.wav) });
  }

  protected async keepTake(): Promise<void> {
    const take = this.take()!;
    this.busy.set(true);
    const saved = await this.store.record(this.clip().name, take.wav, take.text);
    this.busy.set(false);
    if (saved) {
      this.dropTake();
      this.recorded.emit();
    }
  }

  protected dropTake(): void {
    const take = this.take();
    if (take) URL.revokeObjectURL(take.url);
    this.take.set(null);
  }
}
