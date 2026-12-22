import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { Type } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { encodeWav } from './recorder';
import { Sentences } from './sentences';
import { Clip, Trial } from './store';
import { Trials } from './trials';

const word = { word: 'moun', phones: 'm u n', corrected: false };
const clip = (name: string, more: Partial<Clip> = {}): Clip => ({
  name,
  text: `Moun ${name}`,
  checked: false,
  words: [word],
  status: 'missing',
  notes: [],
  version: '0',
  ...more,
});

describe('studio', () => {
  let http: HttpTestingController;
  let page: HTMLElement;
  let fixture: ComponentFixture<unknown>;

  async function open(component: Type<unknown>, url: string, data: unknown): Promise<void> {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(component);
    page = fixture.nativeElement as HTMLElement;
    await answer(url, data);
  }

  async function answer(url: string, data: unknown): Promise<unknown> {
    const request = http.expectOne(url);
    request.flush(data as object);
    await new Promise((done) => setTimeout(done)); // the store updates its lists first
    await fixture.whenStable();
    return request.request.body;
  }

  async function click(label: string): Promise<void> {
    const button = [...page.querySelectorAll('button')].find((b) =>
      (b.getAttribute('aria-label') ?? b.textContent!).trim().startsWith(label),
    )!;
    button.click();
    await fixture.whenStable();
  }

  it('shows recorded and missing sentences in their own lists', async () => {
    await open(Sentences, '/api/clips', [clip('a.wav'), clip('b.wav', { status: 'ready' })]);
    expect(page.textContent).toContain('1 of 2 recorded');
    await click('Not recorded');
    expect([...page.querySelectorAll('h2')].map((h) => h.textContent)).toEqual(['Moun a.wav']);
  });

  it('saves a corrected text', async () => {
    await open(Sentences, '/api/clips', [clip('a.wav')]);
    await click('Edit text');
    page.querySelector('textarea')!.value = 'Moun yo';
    await click('Save text');
    const sent = await answer('/api/clips/a.wav', [clip('a.wav', { text: 'Moun yo' })]);
    expect(sent).toEqual({ text: 'Moun yo', checked: true });
    expect(page.querySelector('h2')!.textContent).toBe('Moun yo');
  });

  it('saves a corrected pronunciation', async () => {
    await open(Sentences, '/api/clips', [clip('a.wav')]);
    await click('Pronunciation of moun');
    await click('ũ');
    await click('Save for every sentence');
    expect(await answer('/api/words', [clip('a.wav')])).toEqual({
      word: 'moun',
      phones: 'm u n ũ',
    });
  });

  it('offers to record a sentence the AI says wrong', async () => {
    const trial: Trial = {
      name: 'step_1_a.wav',
      run: 'r',
      step: 1,
      clip: 'a.wav',
      text: 'Moun',
      verdict: '',
      note: '',
    };
    await open(Trials, '/api/trials', [trial]);
    await answer('/api/clips', [clip('a.wav')]);
    await click('Needs correction');
    await answer('/api/trials/step_1_a.wav', [{ ...trial, verdict: 'wrong' }]);
    expect(page.querySelector('wn-sentence-card')).not.toBeNull();
  });

  it('writes a WAV file', async () => {
    const wav = encodeWav(new Float32Array([0, 2, -1]), 48000);
    const view = new DataView(await wav.arrayBuffer());
    expect(view.byteLength).toBe(50);
    expect(view.getUint32(24, true)).toBe(48000);
    expect([view.getInt16(44, true), view.getInt16(46, true)]).toEqual([0, 32767]);
  });
});
