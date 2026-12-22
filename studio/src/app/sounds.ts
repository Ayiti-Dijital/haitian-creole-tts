import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  computed,
  inject,
  signal,
} from '@angular/core';
import { Recorder } from './recorder';
import { Sound, Store } from './store';

const SECONDS = 5;

/** The 32 sounds and the rules: hear each one, judge it, and record how it should sound. */
@Component({
  selector: 'wn-sounds',
  template: `
    <h1>L’alphabet kreyòl est-il correct ?</h1>
    <p>
      Écoute chaque mot, puis choisis Correct ou Faux. La voix vient de Kokoro, une voix
      d’ordinateur, mais les sons sont les nôtres. Ne juge pas l’accent, juge seulement si c’est le
      bon son.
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
        <b role="status">{{ judged() }} sur {{ sounds.length }} vérifiés, {{ wrong() }} faux</b>
        <button [disabled]="!judged()" (click)="copy()">Copier mes réponses</button>
        <span class="soft" role="status">{{ copied() }}</span>
      </div>
      @for (part of parts(); track part.title) {
        <h2>{{ part.title }}</h2>
        @for (sound of part.sounds; track sound.id) {
          <section [class.rule]="part.rules">
            <h3>{{ sound.title }}</h3>
            <div>
              <div class="row">
                @for (word of sound.words; track word.file) {
                  <button
                    class="word"
                    [attr.aria-label]="'Écouter ' + word.word"
                    (click)="play(example(word.file))"
                  >
                    ▶ <b lang="ht">{{ word.word }}</b> <span class="soft">{{ word.phones }}</span>
                  </button>
                }
              </div>
              <span class="soft">{{ sound.hint }}</span>
            </div>
            <div class="row verdict">
              <button
                class="good"
                [attr.aria-label]="'Correct : ' + sound.title"
                [attr.aria-pressed]="sound.verdict === 'good'"
                (click)="store.judgeSound(sound.id, { verdict: 'good' })"
              >
                Correct
              </button>
              <button
                class="wrong"
                [attr.aria-label]="'Faux : ' + sound.title"
                [attr.aria-pressed]="sound.verdict === 'wrong'"
                (click)="store.judgeSound(sound.id, { verdict: 'wrong' })"
              >
                Faux
              </button>
            </div>
            @if (sound.verdict === 'wrong' || sound.version || (part.rules && sound.verdict)) {
              <div class="more">
                <label>
                  Qu’est-ce qui est différent ? Un mot ou une comparaison suffit.
                  <input
                    maxlength="500"
                    [value]="sound.note"
                    (change)="store.judgeSound(sound.id, { note: note.value.trim() })"
                    #note
                  />
                </label>
                <div class="row">
                  @if (recorder.active() === sound.id) {
                    <button class="rec" (click)="stop(sound)">Arrêter ({{ left() }})</button>
                    <span>Parle maintenant</span>
                  } @else {
                    <button [disabled]="!!recorder.active()" (click)="record(sound)">
                      {{ sound.version ? 'Enregistrer à nouveau' : 'Enregistrer ma voix' }}
                    </button>
                    @if (sound.version) {
                      <button (click)="play(take(sound))">▶ Ma voix</button>
                    }
                  }
                  @if (problem() === sound.id) {
                    <span class="error" role="alert">
                      Le micro ne répond pas. Autorise-le dans le navigateur, puis réessaie.
                    </span>
                  }
                </div>
              </div>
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
      display: grid;
      grid-template-columns: 72px 1fr auto;
      gap: 8px 20px;
      align-items: center;
      padding-block: 14px;
      border-bottom: 1px solid var(--line);
    }
    .rule {
      grid-template-columns: 1fr auto;
    }
    .rule h3 {
      font-size: 21px;
      grid-column: 1 / -1;
    }
    .word {
      background: var(--tint);
      border-color: transparent;
    }
    .word .soft {
      margin-left: 8px;
    }
    .more {
      grid-column: 1 / -1;
      display: grid;
      gap: 10px;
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
      section {
        grid-template-columns: 56px 1fr;
      }
      .rule {
        grid-template-columns: 1fr;
      }
      .verdict {
        grid-column: 1 / -1;
      }
      .verdict button {
        flex: 1;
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
  /** The sound whose recording failed. */
  protected readonly problem = signal('');
  protected readonly copied = signal('');

  private readonly all = computed(() => this.store.sounds() ?? []);
  protected readonly judged = computed(() => this.all().filter((s) => s.verdict).length);
  protected readonly wrong = computed(() => this.all().filter((s) => s.verdict === 'wrong').length);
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
      if (this.all().some((s) => s.id === this.recorder.active())) void this.recorder.stop();
    });
  }

  protected example(file: string): string {
    return `/sounds/${this.voice()}/${file}.mp3`;
  }

  protected take(sound: Sound): string {
    return `/api/sounds/${sound.id}/recording?v=${sound.version}`;
  }

  protected play(url: string): void {
    this.audio.src = url;
    this.audio.play().catch(() => undefined); // another click interrupts it
  }

  protected async record(sound: Sound): Promise<void> {
    this.audio.pause();
    this.problem.set('');
    this.left.set(SECONDS);
    try {
      await this.recorder.start(sound.id);
    } catch {
      this.problem.set(sound.id);
      return;
    }
    this.timer = setInterval(() => {
      this.left.update((left) => left - 1);
      if (!this.left()) void this.stop(sound);
    }, 1000);
  }

  protected async stop(sound: Sound): Promise<void> {
    clearInterval(this.timer);
    const { wav } = await this.recorder.stop();
    await this.store.recordSound(sound.id, wav);
  }

  /** The answers as text, to send to the person who corrects the rules. */
  protected async copy(): Promise<void> {
    const wrong = this.all().filter((s) => s.verdict === 'wrong' || s.note);
    const lines = wrong.map((s) => {
      const words = s.words.map((w) => `${w.word} = ${w.phones}`).join(', ');
      const verdict = s.verdict === 'wrong' ? 'FAUX' : 'correct';
      return `- ${s.title} (${words}) : ${verdict}. ${s.note || 'sans note'}${s.version ? ' [voix enregistrée]' : ''}`;
    });
    const head = `Sons vérifiés : ${this.judged()} sur ${this.all().length}, ${this.wrong()} faux`;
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
