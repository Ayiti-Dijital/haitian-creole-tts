import { provideHttpClient } from '@angular/common/http';
import { provideBrowserGlobalErrorListeners } from '@angular/core';
import { bootstrapApplication } from '@angular/platform-browser';
import { provideRouter } from '@angular/router';
import { App } from './app/app';
import { Sentences } from './app/sentences';
import { Trials } from './app/trials';

bootstrapApplication(App, {
  providers: [
    provideBrowserGlobalErrorListeners(),
    provideHttpClient(),
    provideRouter([
      { path: '', component: Sentences, title: 'Sentences · Wanga Nègès studio' },
      { path: 'trials', component: Trials, title: 'AI trials · Wanga Nègès studio' },
      { path: '**', redirectTo: '' },
    ]),
  ],
}).catch((err) => console.error(err));
