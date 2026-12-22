import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { Type } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { encodeWav } from './recorder';
import { Home } from './home';
import { Listen } from './listen';
import { Record } from './record';
import { Sentences } from './sentences';
import { Sounds } from './sounds';
import { Clip, Sound, SoundWord, Trial } from './store';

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

  async function open(
    component: Type<unknown>,
    url: string,
    data: unknown,
    inputs: { [name: string]: unknown } = {},
  ): Promise<void> {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting(), provideRouter([])],
    });
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(component);
    page = fixture.nativeElement as HTMLElement;
    for (const [name, value] of Object.entries(inputs)) fixture.componentRef.setInput(name, value);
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

  const trial: Trial = {
    name: 'step_1_a.wav',
    run: 'r',
    step: 1,
    clip: 'a.wav',
    text: 'Moun yo la.',
    verdict: '',
    note: '',
    words: [],
  };

  it('shows recorded and missing sentences in their own lists', async () => {
    await open(Sentences, '/api/clips', [clip('a.wav'), clip('b.wav', { status: 'ready' })]);
    await click('Not recorded (1)');
    expect([...page.querySelectorAll('.text')].map((t) => t.textContent)).toEqual(['Moun a.wav']);
  });

  it('shows the next sentence and the progress', async () => {
    await open(Home, '/api/clips', [clip('a.wav', { status: 'ready' }), clip('b.wav')]);
    await answer('/api/trials', [trial]);
    const points = [
      [1, 9, null],
      [500, 4, 5],
    ];
    const training = { name: 'r', step: 500, steps: 1000, stopping: false, message: '', points };
    await answer('/api/training', { ...training, running: true });
    expect(page.querySelector('h1')!.textContent).toBe('Moun b.wav');
    expect(page.textContent).toContain('The AI is learning');
    expect(page.querySelector('.learned')!.getAttribute('d')).toBe('M2.0 5.0L1000.0 185.0');
    await click('Stop training');
    await answer('/api/training/stop', { ...training, running: true, stopping: true });
    expect(page.querySelector<HTMLButtonElement>('button.main')!.disabled).toBe(true);
    fixture.destroy();
  });

  it('saves a corrected text', async () => {
    await open(Record, '/api/clips', [clip('a.wav')], { name: 'a.wav' });
    await click('Correct the text');
    page.querySelector('textarea')!.value = 'Moun yo';
    await click('Save text');
    const sent = await answer('/api/clips/a.wav', [clip('a.wav', { text: 'Moun yo' })]);
    expect(sent).toEqual({ text: 'Moun yo', checked: true });
    expect(page.querySelector('h1')!.textContent).toBe('Moun yo');
  });

  it('saves a corrected pronunciation', async () => {
    await open(Record, '/api/clips', [clip('a.wav')], { name: 'a.wav' });
    await click('Pronunciation of moun');
    await click('ũ');
    await click('Save for every sentence');
    expect(await answer('/api/words', [clip('a.wav')])).toEqual({
      word: 'moun',
      phones: 'm u n ũ',
    });
  });

  it('saves which words the AI says wrong', async () => {
    await open(Listen, '/api/clips', [clip('a.wav')]);
    await answer('/api/trials', [trial]);
    await click('yo');
    await click('Save, next trial');
    const saved = { ...trial, verdict: 'wrong', words: [1] };
    const sent = await answer('/api/trials/step_1_a.wav', [saved]);
    expect(sent).toEqual({ verdict: 'wrong', note: '', words: [1] });
    expect(page.textContent).toContain('You judged every trial');
  });

  it('saves which word is wrong, why, and similar words', async () => {
    const word: SoundWord = {
      word: 'machin',
      file: 'machin',
      phones: 'm a ʃ i n',
      verdict: '',
      note: '',
      version: '',
    };
    const sounds = (more: Partial<SoundWord>): Sound[] => [
      { id: 'rule-in', title: 'in', hint: '', words: [{ ...word, ...more }] },
    ];
    await open(Sounds, '/api/sounds', sounds({}));
    expect(page.querySelector('input')).toBeNull();
    await click('Faux : machin');
    const sent = await answer('/api/sounds/machin', sounds({ verdict: 'wrong' }));
    expect(sent).toEqual({ verdict: 'wrong' });
    expect(page.querySelector('.bar')!.textContent).toContain('1 mots sur 1 vérifiés');
    const note = page.querySelector('input')!;
    note.value = 'plus court ';
    note.dispatchEvent(new Event('change'));
    expect(await answer('/api/sounds/machin', sounds({}))).toEqual({ note: 'plus court' });
    await click('Ajouter un mot : in');
    page.querySelector('input')!.value = 'kizin';
    await click('Ajouter');
    const added = await answer('/api/sounds', sounds({ word: 'kizin', file: '' }));
    expect(added).toEqual({ sound: 'rule-in', word: 'kizin', remove: false });
    expect(page.querySelector('.play')).toBeNull();
  });

  it('writes a WAV file', async () => {
    const wav = encodeWav(new Float32Array([0, 2, -1]), 48000);
    const view = new DataView(await wav.arrayBuffer());
    expect(view.byteLength).toBe(50);
    expect(view.getUint32(24, true)).toBe(48000);
    expect([view.getInt16(44, true), view.getInt16(46, true)]).toEqual([0, 32767]);
  });
});
