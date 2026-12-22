import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  computed,
  inject,
  input,
  signal,
} from '@angular/core';
import { Recorder } from './recorder';
import { Clip, Store, Word } from './store';

const SOUNDS = 'a e ɛ i o ɔ u ã ɛ̃ ɔ̃ ũ p b t d k ɡ f v s z ʃ ʒ m n ŋ l ɣ h w j ɥ'.split(' ');
const STATUS = {
  missing: 'Not recorded',
  ready: 'Recorded',
  problem: 'Record again',
  changed: 'Text changed',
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
        <div class="top">
          <h2>{{ clip().text }}</h2>
          <span class="status {{ clip().status }}">{{ status() }}</span>
        </div>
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
        <div class="edit">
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

      @if (recording()) {
        <div class="row">
          <button type="button" class="rec" (click)="stop()">Stop</button>
          <meter min="0" max="1" low="0.05" high="0.9" optimum="0.4" [value]="recorder.level()">
            Microphone level
          </meter>
          <span role="status">{{
            recorder.level() > 0.95 ? 'Too loud, move back' : 'Recording…'
          }}</span>
        </div>
      } @else if (take(); as take) {
        <div class="row">
          <audio controls [src]="take.url"></audio>
          <button type="button" class="main" [disabled]="busy()" (click)="keepTake()">Keep</button>
          <button type="button" [disabled]="busy()" (click)="start()">Try again</button>
          <button type="button" [disabled]="busy()" (click)="dropTake()">Delete</button>
        </div>
      } @else {
        <div class="row">
          <button
            type="button"
            class="rec"
            [disabled]="!!recorder.active() || editing()"
            (click)="start()"
          >
            {{ clip().status === 'missing' ? 'Record' : 'Record again' }}
          </button>
          @if (clip().status !== 'missing') {
            <audio controls preload="none" [src]="saved()"></audio>
          }
          @if (!editing()) {
            <button type="button" (click)="editing.set(true)">Edit text</button>
          }
          <button
            type="button"
            [attr.aria-pressed]="clip().checked"
            (click)="store.edit(clip().name, clip().text, !clip().checked)"
          >
            {{ clip().checked ? 'Text is correct ✓' : 'Text is correct' }}
          </button>
        </div>
      }
      @if (problem()) {
        <p class="error" role="alert">{{ problem() }}</p>
      }
    </article>
  `,
  styles: `
    .top {
      display: flex;
      flex-wrap: wrap;
      gap: 8px 16px;
      justify-content: space-between;
      align-items: baseline;
    }
    h2 {
      font-size: 24px;
    }
    .status {
      font-weight: 600;
      color: var(--soft);
    }
    .status.ready {
      color: var(--good);
    }
    .status.problem,
    .status.changed {
      color: var(--red);
    }
    form,
    .edit {
      display: grid;
      gap: 12px;
    }
    .edit {
      background: var(--tint);
      padding: 16px;
      border-radius: 10px;
    }
    textarea {
      font-size: 20px;
    }
    .word {
      display: grid;
      padding: 4px 10px;
      text-align: center;
    }
    .word small {
      color: var(--soft);
      font-size: 14px;
    }
    .word[aria-pressed='true'] small {
      color: #fff;
    }
    .corrected {
      border: 2px solid var(--gold);
    }
    .sounds button {
      min-width: 44px;
      padding: 4px;
      font-size: 18px;
    }
    p {
      margin: 0;
    }
    meter {
      flex: 1 1 160px;
      height: 24px;
    }
  `,
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class SentenceCard {
  readonly clip = input.required<Clip>();

  protected readonly store = inject(Store);
  protected readonly recorder = inject(Recorder);
  protected readonly sounds = SOUNDS;

  protected readonly editing = signal(false);
  protected readonly open = signal<Word | null>(null);
  protected readonly phones = signal('');
  protected readonly busy = signal(false);
  protected readonly problem = signal('');
  /** A new recording that is not saved yet, with the text that was read. */
  protected readonly take = signal<{ url: string; wav: Blob; text: string } | null>(null);

  protected readonly status = computed(() => STATUS[this.clip().status]);
  protected readonly recording = computed(() => this.recorder.active() === this.clip().name);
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
    const wav = await this.recorder.stop();
    this.take.set({ wav, text, url: URL.createObjectURL(wav) });
  }

  protected async keepTake(): Promise<void> {
    const take = this.take()!;
    this.busy.set(true);
    if (await this.store.record(this.clip().name, take.wav, take.text)) this.dropTake();
    this.busy.set(false);
  }

  protected dropTake(): void {
    const take = this.take();
    if (take) URL.revokeObjectURL(take.url);
    this.take.set(null);
  }
}
