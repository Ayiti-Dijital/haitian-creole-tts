import { provideHttpClient } from '@angular/common/http';
import { provideBrowserGlobalErrorListeners } from '@angular/core';
import { bootstrapApplication } from '@angular/platform-browser';
import { provideRouter, withComponentInputBinding, withHashLocation } from '@angular/router';
import { App } from './app/app';
import { Home } from './app/home';
import { Listen } from './app/listen';
import { Record } from './app/record';
import { Sentences } from './app/sentences';
import { Sounds } from './app/sounds';

const title = (page: string) => `${page} · Wanga Nègès Studio`;

bootstrapApplication(App, {
  providers: [
    provideBrowserGlobalErrorListeners(),
    provideHttpClient(),
    provideRouter(
      [
        { path: '', component: Home, title: title('Home') },
        { path: 'sons', component: Sounds, title: title('Sons') },
        { path: 'sentences', component: Sentences, title: title('Sentences') },
        { path: 'record', component: Record, title: title('Record') },
        { path: 'record/:name', component: Record, title: title('Record') },
        { path: 'listen', component: Listen, title: title('Listen') },
        { path: '**', redirectTo: '' },
      ],
      withComponentInputBinding(),
      withHashLocation(),
    ),
  ],
}).catch((err) => console.error(err));
