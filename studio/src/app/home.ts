import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  computed,
  inject,
  signal,
} from '@angular/core';
import { RouterLink } from '@angular/router';
import { Store } from './store';

const WIDTH = 1000;
const HEIGHT = 190;

/** Where the project stands, and the one thing to do next. */
@Component({
  imports: [RouterLink],
  selector: 'wn-home',
  template: `
    @if (store.clips()) {
      <section class="next">
        @if (next(); as clip) {
          <div>
            <span class="soft">Next sentence to record</span>
            <h1>{{ clip.text }}</h1>
          </div>
          <a class="button rec big" [routerLink]="['/record', clip.name]">Record</a>
        } @else {
          <h1>Every sentence is recorded</h1>
          <a class="button big" routerLink="/sentences">Add sentences</a>
        }
      </section>
    }

    <section class="steps" aria-label="Progress">
      @for (step of steps(); track step.name) {
        <a [routerLink]="step.link">
          <b>{{ step.name }}</b>
          <span class="number"
            >{{ step.done.toLocaleString('en') }}
            <small>of {{ step.all.toLocaleString('en') }}{{ step.unit }}</small></span
          >
          <span class="bar"><i [style.width.%]="(100 * step.done) / (step.all || 1)"></i></span>
        </a>
      }
    </section>

    @if (store.training(); as training) {
      <section class="panel">
        <div class="head">
          <div>
            <h2>{{ training.running ? 'The AI is learning' : 'The AI is resting' }}</h2>
            <p>
              @if (training.running) {
                Keep the Mac plugged in and open. You can close this page.
              } @else if (training.step) {
                It learned until step {{ training.step.toLocaleString('en') }}.
              } @else {
                It has not learned anything yet.
              }
            </p>
            @if (training.message) {
              <p>{{ training.message }}</p>
            }
          </div>
          <button
            type="button"
            class="main big"
            [disabled]="busy() || training.stopping"
            (click)="train(!training.running)"
          >
            {{
              training.stopping ? 'Saving…' : training.running ? 'Stop training' : 'Start training'
            }}
          </button>
        </div>
        @if (curve(); as curve) {
          <svg
            viewBox="0 0 ${WIDTH} ${HEIGHT}"
            role="img"
            aria-label="Mistakes from the first to the newest training step"
          >
            <path class="grid" d="M0 185H1000M0 125H1000M0 65H1000" />
            <path class="learned" [attr.d]="curve.learned" />
            <path class="fresh" [attr.d]="curve.fresh" />
          </svg>
          <p class="key">
            <span><b class="k1">Solid line:</b> mistakes on sentences it learned</span>
            <span><b class="k2">Dashed line:</b> mistakes on new sentences</span>
            <a href="/training">All details</a>
          </p>
        }
      </section>
    }

    <section>
      <div class="head">
        <h2>The AI’s newest trials</h2>
        @if (store.trials()?.length) {
          <a routerLink="/listen">Listen to all {{ store.trials()?.length }}</a>
        }
      </div>
      <ul>
        @for (trial of store.trials()?.slice(0, 3); track trial.run + trial.name) {
          <li>
            <span>{{ trial.text }}</span>
            <b [class]="trial.verdict">{{ verdict[trial.verdict || 'open'] }}</b>
          </li>
        } @empty {
          <li class="soft">None yet. The AI speaks its first sentences during the training.</li>
        }
      </ul>
    </section>
  `,
  styles: `
    :host {
      display: grid;
      gap: 48px;
      padding-top: 24px;
    }
    .next,
    .head {
      display: flex;
      flex-wrap: wrap;
      gap: 16px 40px;
      align-items: end;
      justify-content: space-between;
    }
    .next > div {
      flex: 1 1 420px;
    }
    .next h1 {
      margin-top: 8px;
    }
    .steps {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
      gap: 28px 32px;
    }
    .steps a {
      display: grid;
      gap: 6px;
      color: inherit;
      text-decoration: none;
    }
    .number {
      font:
        700 36px/1.2 Georgia,
        serif;
    }
    small {
      font-size: 17px;
      color: var(--soft);
    }
    .bar {
      height: 10px;
      border-radius: 5px;
      background: light-dark(#dce8fa, #2c3868);
      overflow: hidden;
    }
    .bar i {
      display: block;
      height: 100%;
      background: light-dark(#12246b, #9db4f5);
    }
    .panel {
      display: grid;
      gap: 16px;
    }
    .head {
      align-items: center;
    }
    .head > div {
      flex: 1 1 340px;
    }
    p {
      margin: 6px 0 0;
      color: var(--soft);
    }
    svg {
      display: block;
      width: 100%;
    }
    path {
      fill: none;
      stroke-width: 4;
      stroke-linejoin: round;
    }
    .grid {
      stroke: var(--line);
      stroke-width: 1;
    }
    .learned {
      stroke: light-dark(#12246b, #9db4f5);
    }
    .fresh {
      stroke: light-dark(#c67f00, #f2a20c);
      stroke-dasharray: 10 8;
    }
    .k1 {
      color: light-dark(#12246b, #9db4f5);
    }
    .k2 {
      color: light-dark(#8a5800, #f2a20c);
    }
    .key {
      display: flex;
      flex-wrap: wrap;
      gap: 4px 28px;
    }
    a {
      color: inherit;
    }
    .rec {
      color: #fff;
    }
    ul {
      list-style: none;
      margin: 12px 0 0;
      padding: 0;
    }
    li {
      display: flex;
      flex-wrap: wrap;
      gap: 4px 24px;
      justify-content: space-between;
      padding: 14px 0;
      border-top: 1px solid var(--line);
      font-size: 18px;
    }
    .good {
      color: var(--good);
    }
    .wrong {
      color: var(--red);
    }
  `,
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class Home {
  protected readonly store = inject(Store);
  protected readonly verdict = { good: 'Good', wrong: 'Needs correction', open: 'Not judged' };

  protected readonly busy = signal(false);

  protected readonly next = computed(() => this.store.clips()?.find((c) => c.status !== 'ready'));

  protected readonly steps = computed(() => {
    const clips = this.store.clips() ?? [];
    const trials = this.store.trials() ?? [];
    const training = this.store.training();
    const [checked, recorded, judged] = [
      clips.filter((clip) => clip.checked),
      clips.filter((clip) => clip.status === 'ready'),
      trials.filter((trial) => trial.verdict),
    ].map((list) => list.length);
    const step = (name: string, link: string, done: number, all: number, unit = '') => ({
      name,
      link,
      done,
      all,
      unit,
    });
    return [
      step('1. Check the text', '/sentences', checked, clips.length),
      step('2. Record', '/record', recorded, clips.length),
      step('3. Train the AI', '/', training?.step ?? 0, training?.steps ?? 0, ' steps'),
      step('4. Listen and correct', '/listen', judged, trials.length, ' judged'),
    ];
  });

  protected readonly curve = computed(() => {
    const points = this.store.training()?.points ?? [];
    if (points.length < 2) return null;
    const values = points.flatMap(([, a, b]) => (b === null ? [a] : [a, b]));
    const [low, high] = [Math.min(...values), Math.max(...values)];
    const last = points[points.length - 1][0];
    const line = (column: 1 | 2) =>
      points
        .filter((point) => point[column] !== null)
        .map((point) => {
          const x = (WIDTH * point[0]) / last;
          const y = 5 + ((HEIGHT - 10) * (high - point[column]!)) / (high - low || 1);
          return `${x.toFixed(1)} ${y.toFixed(1)}`;
        })
        .join('L');
    const path = (column: 1 | 2) => (line(column) ? `M${line(column)}` : '');
    return { learned: path(1), fresh: path(2) };
  });

  protected async train(on: boolean): Promise<void> {
    this.busy.set(true);
    await this.store.train(on);
    this.busy.set(false);
  }

  constructor() {
    void this.store.loadClips();
    void this.store.loadTrials();
    void this.store.loadTraining();
    const timer = setInterval(() => void this.store.loadTraining(), 5000);
    inject(DestroyRef).onDestroy(() => clearInterval(timer));
  }
}
