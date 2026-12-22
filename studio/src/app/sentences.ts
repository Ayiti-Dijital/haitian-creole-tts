import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { Clip, Store } from './store';

const STATUS = {
  missing: 'Not recorded',
  ready: 'Recorded',
  problem: 'Record again',
  changed: 'Text changed',
};

const FILTERS: { name: string; test: (clip: Clip) => boolean }[] = [
  { name: 'All', test: () => true },
  { name: 'Text to check', test: (clip) => !clip.checked },
  { name: 'Not recorded', test: (clip) => clip.status === 'missing' },
  { name: 'Recorded', test: (clip) => clip.status === 'ready' },
  { name: 'Record again', test: (clip) => clip.status === 'problem' || clip.status === 'changed' },
];

/** Every sentence and its state. A click opens it for correcting and recording. */
@Component({
  imports: [RouterLink],
  selector: 'wn-sentences',
  template: `
    <h1>Sentences</h1>
    @if (store.clips()) {
      <div class="row filters">
        @for (item of filters(); track item.name; let i = $index) {
          <button type="button" [attr.aria-pressed]="i === filter()" (click)="filter.set(i)">
            {{ item.name }} ({{ item.count }})
          </button>
        }
      </div>
      <ul>
        @for (clip of shown(); track clip.name) {
          <li>
            <a [routerLink]="['/record', clip.name]">
              <span class="text">{{ clip.text }}</span>
              <span class="soft">{{ clip.checked ? 'Text is correct' : 'Check the text' }}</span>
              <b class="{{ clip.status }}">{{ status[clip.status] }}</b>
            </a>
          </li>
        } @empty {
          <li class="soft">Nothing here.</li>
        }
      </ul>
      <form class="row" (submit)="$event.preventDefault(); add(text)">
        <input
          #text
          aria-label="New sentence"
          placeholder="Add a Kreyòl sentence"
          maxlength="300"
        />
        <button class="main">Add</button>
      </form>
    }
  `,
  styles: `
    .filters {
      margin-block: 20px 24px;
    }
    ul {
      list-style: none;
      margin: 0 0 28px;
      padding: 0;
      border-bottom: 1px solid var(--line);
    }
    li {
      border-top: 1px solid var(--line);
    }
    li a {
      display: grid;
      grid-template-columns: 1fr 130px 120px;
      gap: 2px 24px;
      align-items: baseline;
      padding: 14px 0;
      color: inherit;
      text-decoration: none;
    }
    li a:hover .text {
      text-decoration: underline;
    }
    .text {
      font-size: 20px;
    }
    b.ready {
      color: var(--good);
    }
    b.problem,
    b.changed {
      color: var(--red);
    }
    b.missing {
      color: var(--soft);
    }
    input {
      flex: 1 1 260px;
      width: auto;
    }
    @media (max-width: 640px) {
      li a {
        grid-template-columns: 1fr 1fr;
      }
      .text {
        grid-column: 1 / -1;
      }
    }
  `,
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class Sentences {
  protected readonly store = inject(Store);
  protected readonly status = STATUS;
  protected readonly filter = signal(0);
  protected readonly filters = computed(() =>
    FILTERS.map(({ name, test }) => ({
      name,
      count: (this.store.clips() ?? []).filter(test).length,
    })),
  );
  protected readonly shown = computed(() =>
    (this.store.clips() ?? []).filter(FILTERS[this.filter()].test),
  );

  constructor() {
    void this.store.loadClips();
  }

  protected async add(input: HTMLInputElement): Promise<void> {
    if (input.value.trim() && (await this.store.add(input.value))) {
      input.value = '';
      this.filter.set(0);
    }
  }
}
