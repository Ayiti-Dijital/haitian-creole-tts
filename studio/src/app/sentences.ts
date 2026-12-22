import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { SentenceCard } from './sentence-card';
import { Clip, Store } from './store';

const FILTERS: { name: string; test: (clip: Clip) => boolean }[] = [
  { name: 'All', test: () => true },
  { name: 'Text to check', test: (clip) => !clip.checked },
  { name: 'Not recorded', test: (clip) => clip.status === 'missing' },
  { name: 'Recorded', test: (clip) => clip.status === 'ready' },
  { name: 'Record again', test: (clip) => clip.status === 'problem' || clip.status === 'changed' },
];

/** The list of sentences: correct them, then record them. */
@Component({
  imports: [SentenceCard],
  selector: 'wn-sentences',
  template: `
    <h1>Sentences</h1>
    @if (store.clips(); as clips) {
      <p>{{ recorded() }} of {{ clips.length }} recorded, {{ checked() }} texts checked.</p>
      <progress
        [value]="recorded()"
        [max]="clips.length"
        aria-label="Recorded sentences"
      ></progress>
      <div class="row filters">
        @for (item of filters(); track item.name; let i = $index) {
          <button type="button" [attr.aria-pressed]="i === filter()" (click)="show(i)">
            {{ item.name }} ({{ item.count }})
          </button>
        }
      </div>
      @for (clip of shown(); track clip.name) {
        <wn-sentence-card [clip]="clip" />
      } @empty {
        <p class="soft">Nothing here.</p>
      }
      <form class="row" (submit)="$event.preventDefault(); add(text)">
        <input
          #text
          aria-label="New sentence"
          placeholder="Add a Kreyòl sentence"
          maxlength="300"
        />
        <button class="main">Add</button>
      </form>
    } @else if (!store.error()) {
      <p>Loading…</p>
    }
  `,
  styles: `
    h1 {
      font-size: 36px;
    }
    progress {
      width: 100%;
      height: 12px;
      accent-color: var(--gold);
    }
    .filters {
      margin-block: 16px 24px;
    }
    form {
      border-top: 1px solid var(--line);
      padding-top: 20px;
    }
    input {
      flex: 1 1 260px;
      width: auto;
    }
  `,
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class Sentences {
  protected readonly store = inject(Store);
  protected readonly filter = signal(0);
  /** The clips of the chosen list. They stay in place while you work on them. */
  private readonly names = signal<Set<string> | null>(null);

  protected readonly recorded = computed(() => this.count((clip) => clip.status === 'ready'));
  protected readonly checked = computed(() => this.count((clip) => clip.checked));
  protected readonly filters = computed(() =>
    FILTERS.map(({ name, test }) => ({ name, count: this.count(test) })),
  );
  protected readonly shown = computed(() => {
    const names = this.names();
    return (this.store.clips() ?? []).filter((clip) => !names || names.has(clip.name));
  });

  constructor() {
    void this.store.loadClips();
  }

  protected show(index: number): void {
    this.filter.set(index);
    const clips = (this.store.clips() ?? []).filter(FILTERS[index].test);
    this.names.set(index ? new Set(clips.map((clip) => clip.name)) : null);
  }

  protected async add(input: HTMLInputElement): Promise<void> {
    if (input.value.trim() && (await this.store.add(input.value))) {
      input.value = '';
      this.show(0);
    }
  }

  private count(test: (clip: Clip) => boolean): number {
    return (this.store.clips() ?? []).filter(test).length;
  }
}
