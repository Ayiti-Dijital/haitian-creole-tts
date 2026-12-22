import {
  ChangeDetectionStrategy,
  Component,
  computed,
  inject,
  linkedSignal,
  signal,
} from '@angular/core';
import { RouterLink } from '@angular/router';
import { Store } from './store';

/** What the AI said during training: compare it with the person and mark the wrong words. */
@Component({
  imports: [RouterLink],
  selector: 'wn-listen',
  template: `
    @if (trial(); as trial) {
      <div>
        <b class="soft"
          >Trial {{ index() + 1 }} of {{ trials().length }}, after
          {{ trial.step.toLocaleString('en') }} steps</b
        >
        <h1>{{ trial.text }}</h1>
      </div>

      <div class="voices">
        <div class="voice ai">
          <audio #ai [src]="sound()"></audio>
          <button type="button" aria-label="Play the AI" (click)="ai.play()">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 4l13 8-13 8z" /></svg>
          </button>
          <span><b>The AI</b>Speaks the sentence by itself</span>
        </div>
        <div class="voice">
          @if (recording(); as url) {
            <audio #person [src]="url"></audio>
            <button type="button" aria-label="Play the person" (click)="person.play()">
              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 4l13 8-13 8z" /></svg>
            </button>
          }
          <span
            ><b>The person</b
            >{{ recording() ? 'Your recording, to compare' : 'Not recorded yet' }}</span
          >
        </div>
      </div>

      <div class="words">
        <h2>Which words sound wrong?</h2>
        <div class="row">
          @for (word of trial.text.split(' '); track $index) {
            <button
              type="button"
              [attr.aria-pressed]="wrong().includes($index)"
              (click)="mark($index)"
            >
              {{ word }}
            </button>
          }
        </div>
      </div>

      <div class="panel">
        <label for="note">What do you hear? (optional)</label>
        <input
          id="note"
          maxlength="500"
          [value]="note()"
          (input)="note.set($any($event.target).value)"
        />
        @if (clip(); as clip) {
          <a class="button" [routerLink]="['/record', clip.name]"
            >Correct or record this sentence</a
          >
        }
      </div>

      <div class="end">
        <button type="button" [disabled]="!index()" (click)="chosen.set(index() - 1)">
          Previous
        </button>
        <button type="button" class="main big" (click)="save()">
          {{ wrong().length || note() ? 'Save, next trial' : 'Good, next trial' }}
        </button>
      </div>
    } @else if (store.trials()) {
      <h1>{{ trials().length ? 'You judged every trial' : 'No trials yet' }}</h1>
      <p>
        @if (trials().length) {
          <button type="button" (click)="chosen.set(0)">Listen again</button>
        } @else {
          During the training, the AI speaks sentences here, and you say which words sound wrong.
        }
      </p>
    }
  `,
  styles: `
    :host {
      display: grid;
      gap: 32px;
      max-width: 960px;
      margin: auto;
      padding-top: 16px;
    }
    h1 {
      margin-top: 8px;
    }
    .voices {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(min(100%, 280px), 1fr));
      gap: 20px;
    }
    .voice {
      display: flex;
      gap: 20px;
      align-items: center;
      padding: 24px;
      border-radius: 14px;
      background: var(--tint);
    }
    .voice b {
      display: block;
      font-size: 22px;
    }
    .voice button {
      flex: none;
      width: 64px;
      height: 64px;
      padding: 19px;
      border: 0;
      border-radius: 50%;
      background: var(--navy);
      color: #fff;
    }
    .ai {
      background: var(--navy);
      color: #fff;
    }
    .ai button {
      background: var(--gold);
      color: #161c3b;
    }
    svg {
      display: block;
      fill: currentColor;
    }
    .words {
      display: grid;
      gap: 14px;
    }
    .words button {
      font-size: 20px;
      font-weight: 600;
      min-height: 52px;
    }
    .words button[aria-pressed='true'] {
      background: #c00d2e;
      border-color: #c00d2e;
    }
    .panel {
      display: grid;
      gap: 12px;
      justify-items: start;
    }
    label {
      font-weight: 600;
    }
    .end {
      display: flex;
      flex-wrap: wrap;
      gap: 12px;
      justify-content: space-between;
      align-items: center;
    }
  `,
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class Listen {
  protected readonly store = inject(Store);

  protected readonly trials = computed(() => this.store.trials() ?? []);
  /** The trial on the screen: at first the first one without an answer. */
  protected readonly chosen = signal<number | null>(null);
  protected readonly index = computed(() => this.chosen() ?? this.trials().length);
  protected readonly trial = computed(() => this.trials().at(this.index()));
  protected readonly wrong = linkedSignal(() => this.trial()?.words ?? []);
  protected readonly note = linkedSignal(() => this.trial()?.note ?? '');
  protected readonly clip = computed(() =>
    this.store.clips()?.find((clip) => clip.name === this.trial()?.clip),
  );
  protected readonly recording = computed(() => {
    const clip = this.clip();
    if (!clip || clip.status === 'missing') return '';
    return `${this.store.path(clip.name)}/recording?v=${clip.version}`;
  });
  protected readonly sound = computed(() => {
    const trial = this.trial()!;
    return `/samples/${encodeURIComponent(trial.name)}?run=${encodeURIComponent(trial.run)}`;
  });

  constructor() {
    void this.store.loadClips();
    void this.store.loadTrials().then(() => this.next(0));
  }

  protected mark(word: number): void {
    this.wrong.update((words) =>
      words.includes(word) ? words.filter((w) => w !== word) : [...words, word],
    );
  }

  protected async save(): Promise<void> {
    const at = this.index();
    if (await this.store.judge(this.trial()!.name, this.wrong(), this.note().trim())) {
      this.next(at + 1);
    }
  }

  private next(from: number): void {
    const later = this.trials().findIndex((trial, i) => i >= from && !trial.verdict);
    const open = later < 0 ? this.trials().findIndex((trial) => !trial.verdict) : later;
    this.chosen.set(open < 0 ? this.trials().length : open);
  }
}
