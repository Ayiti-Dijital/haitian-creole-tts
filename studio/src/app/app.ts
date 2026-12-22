import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { Store } from './store';

@Component({
  imports: [RouterOutlet, RouterLink, RouterLinkActive],
  selector: 'wn-root',
  template: `
    <header>
      <div class="wrap bar">
        <b>Wanga Nègès studio</b>
        <nav>
          <a routerLink="/" routerLinkActive="on" [routerLinkActiveOptions]="{ exact: true }"
            >Sentences</a
          >
          <a routerLink="/trials" routerLinkActive="on">AI trials</a>
          <a href="/training">Training</a>
        </nav>
      </div>
    </header>
    <main class="wrap">
      <p class="error" role="alert">{{ store.error() }}</p>
      <router-outlet />
    </main>
  `,
  styles: `
    header {
      background: var(--navy);
      color: #fff;
    }
    .bar {
      display: flex;
      flex-wrap: wrap;
      gap: 4px 32px;
      align-items: center;
      padding-block: 12px;
    }
    b {
      font:
        700 24px Georgia,
        serif;
    }
    nav {
      display: flex;
      gap: 4px;
    }
    a {
      color: #fff;
      padding: 10px 12px;
      text-decoration: none;
      border-bottom: 3px solid transparent;
    }
    a.on {
      border-color: var(--gold);
      font-weight: 700;
    }
    main {
      padding-block: 16px 64px;
    }
    .error:empty {
      display: none;
    }
  `,
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class App {
  protected readonly store = inject(Store);
}
