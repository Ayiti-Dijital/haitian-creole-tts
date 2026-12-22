import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  computed,
  inject,
  signal,
} from '@angular/core';
import { Recorder } from './recorder';
import { Sound, SoundWord, Store } from './store';

const SECONDS = 5;

/** The 32 sounds and the rules, word by word: hear it, judge it, record it, add similar words. */
@Component({
  selector: 'wn-sounds',
  template: `
    <h1>Comment dis-tu ces mots ?</h1>
    <p>
      Écoute l’ordinateur, puis dis le mot comme toi, tu le dis en kreyòl. Tu peux enregistrer
      chaque mot, même s’il est presque correct mais sonne trop français.
    </p>
    <div class="row">
      <b>Voix</b>
      <button [attr.aria-pressed]="voice() === 'f'" (click)="voice.set('f')">Femme</button>
      <button [attr.aria-pressed]="voice() === 'm'" (click)="voice.set('m')">Homme</button>
      <button (click)="play(example('sentence'))">▶ Écouter une phrase</button>
    </div>
    <p class="soft" lang="ht">
      Granmoun nan ap travay nan jaden an depi maten. Papa m ap koute nouvèl nan radyo a.
    </p>

    @if (store.sounds(); as sounds) {
      <div class="bar row">
        <b role="status">
          {{ done().length }} mots sur {{ words().length }} vérifiés, {{ voices() }} avec ta voix
        </b>
        <button [disabled]="!done().length" (click)="copy()">Copier mes réponses</button>
        <span class="soft" role="status">{{ copied() }}</span>
      </div>
      @for (part of parts(); track part.title) {
        <h2>{{ part.title }}</h2>
        @for (sound of part.sounds; track sound.id) {
          <section [class.rule]="part.rules">
            <h3>{{ sound.title }}</h3>
            <p class="soft">{{ sound.hint }}</p>
            @for (word of sound.words; track word.word) {
              <div class="word">
                @if (word.file) {
                  <button
                    class="play"
                    [attr.aria-label]="'Écouter ' + word.word"
                    (click)="play(example(word.file))"
                  >
                    ▶ <b lang="ht">{{ word.word }}</b> <span class="soft">{{ word.phones }}</span>
                  </button>
                } @else {
                  <span
                    ><b lang="ht">{{ word.word }}</b>
                    <span class="soft">{{ word.phones }}</span></span
                  >
                }
                <div class="row">
                  <button
                    class="good"
                    [attr.aria-label]="'Correct : ' + word.word"
                    [attr.aria-pressed]="word.verdict === 'good'"
                    (click)="store.judgeWord(word.word, { verdict: 'good' })"
                  >
                    Correct
                  </button>
                  <button
                    class="wrong"
                    [attr.aria-label]="'Faux : ' + word.word"
                    [attr.aria-pressed]="word.verdict === 'wrong'"
                    (click)="store.judgeWord(word.word, { verdict: 'wrong' })"
                  >
                    Faux
                  </button>
                  @if (recorder.active() === word.word) {
                    <button class="rec" (click)="stop(word.word)">Arrêter ({{ left() }})</button>
                  } @else {
                    <button
                      [disabled]="!!recorder.active()"
                      [attr.aria-description]="word.word"
                      (click)="record(word.word)"
                    >
                      {{ word.version ? 'Refaire' : 'Enregistrer' }}
                    </button>
                    @if (word.version) {
                      <button
                        [attr.aria-label]="'Écouter ma voix : ' + word.word"
                        (click)="play(take(word))"
                      >
                        ▶ Ma voix
                      </button>
                    }
                  }
                  @if (!word.file) {
                    <button
                      class="quiet"
                      [attr.aria-label]="'Retirer ' + word.word"
                      (click)="store.addWord(sound.id, word.word, true)"
                    >
                      Retirer
                    </button>
                  }
                </div>
                @if (word.verdict === 'wrong' || word.version || word.note) {
                  <label>
                    Qu’est-ce qui est différent ? (si tu veux)
                    <input
                      maxlength="500"
                      [value]="word.note"
                      (change)="store.judgeWord(word.word, { note: note.value.trim() })"
                      #note
                    />
                  </label>
                }
                @if (problem() === word.word) {
                  <span class="error" role="alert">
                    Le micro ne répond pas. Autorise-le dans le navigateur, puis réessaie.
                  </span>
                }
              </div>
            }
            @if (adding() === sound.id) {
              <form class="row" (submit)="$event.preventDefault(); add(sound.id, fresh)">
                <input
                  lang="ht"
                  maxlength="40"
                  placeholder="Un mot avec le même son"
                  [attr.aria-label]="'Nouveau mot : ' + sound.title"
                  #fresh
                />
                <button>Ajouter</button>
              </form>
            } @else {
              <button
                class="quiet"
                [attr.aria-label]="'Ajouter un mot : ' + sound.title"
                (click)="adding.set(sound.id)"
              >
                + Ajouter un mot
              </button>
            }
          </section>
        }
      }
    }
  `,
  host: { lang: 'fr' },
  styles: `
    h1 {
      font-size: clamp(30px, 4vw, 42px);
    }
    h2 {
      margin-block: 32px 12px;
    }
    h3 {
      margin: 0;
      font:
        700 34px/1.1 'Iowan Old Style',
        Palatino,
        Georgia,
        serif;
    }
    .bar {
      position: sticky;
      top: 0;
      background: var(--bg);
      padding-block: 10px;
      border-bottom: 1px solid var(--line);
    }
    .bar b {
      margin-right: 16px;
    }
    section {
      padding-block: 16px;
      border-top: 1px solid var(--line);
    }
    section p {
      margin: 2px 0 8px;
    }
    .rule h3 {
      font-size: 21px;
    }
    .word {
      display: grid;
      grid-template-columns: minmax(190px, 1fr) auto;
      gap: 8px 16px;
      align-items: center;
      padding-block: 8px;
    }
    .word > label,
    .word > .error {
      grid-column: 1 / -1;
    }
    .word .soft {
      margin-left: 8px;
    }
    .play {
      background: var(--tint);
      border-color: transparent;
      justify-self: start;
    }
    .quiet {
      border-style: dashed;
    }
    form input {
      width: auto;
      flex: 1 1 200px;
    }
    .good[aria-pressed='true'] {
      background: #11703c;
      border-color: #11703c;
    }
    .wrong[aria-pressed='true'] {
      background: #c00d2e;
      border-color: #c00d2e;
    }
    @media (max-width: 640px) {
      .word {
        grid-template-columns: 1fr;
      }
      .word button {
        flex: 1 1 auto;
      }
    }
  `,
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class Sounds {
  protected readonly store = inject(Store);
  protected readonly recorder = inject(Recorder);

  protected readonly voice = signal<'f' | 'm'>('f');
  /** Seconds until the recording stops by itself. */
  protected readonly left = signal(SECONDS);
  /** The word whose recording failed. */
  protected readonly problem = signal('');
  protected readonly copied = signal('');
  /** The sound that gets a new word. */
  protected readonly adding = signal('');

  private readonly all = computed(() => this.store.sounds() ?? []);
  /** Every word once. */
  protected readonly words = computed(() => [
    ...new Map(this.all().flatMap((s) => s.words.map((w) => [w.word, w] as const))).values(),
  ]);
  protected readonly done = computed(() => this.words().filter((w) => w.verdict || w.version));
  protected readonly voices = computed(() => this.words().filter((w) => w.version).length);
  protected readonly parts = computed(() => [
    { title: '1. Les 32 sons', rules: false, sounds: this.all().filter((s) => !isRule(s)) },
    { title: '2. Les 11 règles', rules: true, sounds: this.all().filter(isRule) },
  ]);

  private readonly audio = new Audio();
  private timer?: ReturnType<typeof setInterval>;

  constructor() {
    void this.store.loadSounds();
    inject(DestroyRef).onDestroy(() => {
      this.audio.pause();
      clearInterval(this.timer);
      if (this.words().some((w) => w.word === this.recorder.active())) void this.recorder.stop();
    });
  }

  protected example(file: string): string {
    return `/sounds/${this.voice()}/${file}.mp3`;
  }

  protected take(word: SoundWord): string {
    return `${this.store.soundPath(word.word)}/recording?v=${word.version}`;
  }

  protected play(url: string): void {
    this.audio.src = url;
    this.audio.play().catch(() => undefined); // another click interrupts it
  }

  protected async record(word: string): Promise<void> {
    this.audio.pause();
    this.problem.set('');
    this.left.set(SECONDS);
    try {
      await this.recorder.start(word);
    } catch {
      this.problem.set(word);
      return;
    }
    this.timer = setInterval(() => {
      this.left.update((left) => left - 1);
      if (!this.left()) void this.stop(word);
    }, 1000);
  }

  protected async stop(word: string): Promise<void> {
    clearInterval(this.timer);
    const { wav } = await this.recorder.stop();
    await this.store.recordWord(word, wav);
  }

  protected async add(sound: string, field: HTMLInputElement): Promise<void> {
    if (await this.store.addWord(sound, field.value)) field.value = '';
  }

  /** The answers as text, to send to the person who corrects the rules. */
  protected async copy(): Promise<void> {
    const lines = this.done().map((w) => {
      const verdict = { good: 'correct', wrong: 'FAUX', '': 'sans avis' }[w.verdict];
      const more = [w.note, w.version && 'voix enregistrée'].filter(Boolean).join(', ');
      return `- ${w.word} (${w.phones}) : ${verdict}${more && `, ${more}`}`;
    });
    const head = `Mots vérifiés : ${lines.length} sur ${this.words().length}`;
    try {
      await navigator.clipboard.writeText([head, ...lines].join('\n'));
      this.copied.set('Copié');
    } catch {
      this.copied.set('La copie n’a pas marché');
    }
  }
}

function isRule(sound: Sound): boolean {
  return sound.id.startsWith('rule-');
}
