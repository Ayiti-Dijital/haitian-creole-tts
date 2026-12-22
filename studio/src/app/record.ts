import { ChangeDetectionStrategy, Component, computed, inject, input } from '@angular/core';
import { Router, RouterLink } from '@angular/router';
import { SentenceCard } from './sentence-card';
import { Clip, Store } from './store';

/** One sentence at a time. Without a name in the address, it opens the next one to record. */
@Component({
  imports: [RouterLink, SentenceCard],
  selector: 'wn-record',
  template: `
    @if (clip(); as clip) {
      <div class="steps">
        @if (before(); as name) {
          <a class="button" [routerLink]="['/record', name]">Previous</a>
        } @else {
          <span></span>
        }
        <b class="soft">Sentence {{ index() + 1 }} of {{ clips().length }}</b>
        @if (after(); as name) {
          <a class="button" [routerLink]="['/record', name]">Next</a>
        } @else {
          <span></span>
        }
      </div>
      <!-- A new card for each sentence, so that nothing of the last one stays. -->
      @for (one of [clip]; track one.name) {
        <wn-sentence-card [clip]="one" (recorded)="goOn()" />
      }
    } @else if (store.clips()) {
      <h1>Every sentence is recorded</h1>
      <p><a routerLink="/sentences">See the sentences or add new ones</a></p>
    }
  `,
  styles: `
    .steps {
      display: grid;
      grid-template-columns: 1fr auto 1fr;
      align-items: center;
      margin-bottom: 32px;
    }
    .steps > :first-child {
      justify-self: start;
    }
    .steps > :last-child {
      justify-self: end;
    }
  `,
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class Record {
  readonly name = input<string>();

  protected readonly store = inject(Store);
  private readonly router = inject(Router);

  protected readonly clips = computed(() => this.store.clips() ?? []);
  protected readonly index = computed(() =>
    this.clips().findIndex((clip) => clip.name === this.name()),
  );
  protected readonly clip = computed<Clip | undefined>(() => this.clips()[this.index()]);
  protected readonly before = computed(() => this.clips()[this.index() - 1]?.name);
  protected readonly after = computed(() => this.clips()[this.index() + 1]?.name);

  constructor() {
    void this.store.loadClips().then(() => {
      if (!this.clip()) this.open(true);
    });
  }

  /** After a good recording comes the next sentence; a bad one stays, with its warnings. */
  protected goOn(): void {
    if (this.clip()?.status === 'ready') this.open(false);
  }

  private open(replaceUrl: boolean): void {
    const start = this.index() + 1;
    const next = [...this.clips().slice(start), ...this.clips().slice(0, start)].find(
      (clip) => clip.status !== 'ready',
    );
    void this.router.navigate(next ? ['/record', next.name] : ['/record'], { replaceUrl });
  }
}
