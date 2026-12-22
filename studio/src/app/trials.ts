import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';
import { SentenceCard } from './sentence-card';
import { Store, Trial } from './store';

/** What the AI said during training: listen, judge, and record what it gets wrong. */
@Component({
  imports: [SentenceCard],
  selector: 'wn-trials',
  template: `
    <h1>AI trials</h1>
    @if (store.trials(); as trials) {
      @if (trials.length) {
        <p>
          {{ good() }} good, {{ wrong() }} wrong, {{ trials.length - good() - wrong() }} to judge.
        </p>
      } @else {
        <p>
          No trials yet. During training, the AI reads sentences here, and you say whether they
          sound right.
        </p>
      }
      @for (trial of trials; track trial.run + trial.name) {
        <article [attr.aria-label]="trial.text">
          <h2>{{ trial.text }}</h2>
          <div class="row">
            <audio controls preload="none" [src]="sound(trial)"></audio>
            <span class="soft">Step {{ trial.step }}</span>
            <button
              type="button"
              [attr.aria-pressed]="trial.verdict === 'good'"
              (click)="judge(trial, 'good', '')"
            >
              Good
            </button>
            <button
              type="button"
              [attr.aria-pressed]="trial.verdict === 'wrong'"
              (click)="judge(trial, 'wrong', trial.note)"
            >
              Needs correction
            </button>
          </div>
          @if (trial.verdict === 'wrong') {
            <input
              aria-label="What is wrong?"
              placeholder="What is wrong? For example: “solèy” sounds like “sole”"
              maxlength="500"
              [value]="trial.note"
              (change)="judge(trial, 'wrong', $any($event.target).value)"
            />
            @if (clips().get(trial.clip); as clip) {
              <p>Correct the text or a pronunciation, or record it so that the AI can learn it:</p>
              <wn-sentence-card [clip]="clip" />
            }
          }
        </article>
      }
    } @else if (!store.error()) {
      <p>Loading…</p>
    }
  `,
  styles: `
    h1 {
      font-size: 36px;
    }
    h2 {
      font-size: 24px;
    }
    p {
      margin-block: 8px;
    }
    wn-sentence-card {
      background: var(--tint);
      border-radius: 10px;
      padding-inline: 16px;
    }
  `,
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class Trials {
  protected readonly store = inject(Store);

  protected readonly good = computed(() => this.count('good'));
  protected readonly wrong = computed(() => this.count('wrong'));
  protected readonly clips = computed(
    () => new Map((this.store.clips() ?? []).map((clip) => [clip.name, clip])),
  );

  constructor() {
    void this.store.loadTrials().then((loaded) => loaded && this.store.loadClips());
  }

  protected sound(trial: Trial): string {
    return `/samples/${encodeURIComponent(trial.name)}?run=${encodeURIComponent(trial.run)}`;
  }

  /** Clicking the chosen button again takes the answer back. */
  protected judge(trial: Trial, verdict: 'good' | 'wrong', note: string): void {
    const undo = trial.verdict === verdict && trial.note === note;
    void this.store.judge(trial.name, undo ? '' : verdict, undo ? '' : note);
  }

  private count(verdict: Trial['verdict']): number {
    return (this.store.trials() ?? []).filter((trial) => trial.verdict === verdict).length;
  }
}
