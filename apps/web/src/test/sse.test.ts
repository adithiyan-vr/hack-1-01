import { describe, expect, it, vi, afterEach } from 'vitest';
import {
  connectSseStream,
  createSseParser,
  ParsedSseFrame,
  TypedSseEvent,
} from '@/lib/sse';
import { registerAuthTokenGetter } from '@/lib/api';

describe('createSseParser', () => {
  it('parses chunked frames, CRLF, multi-line data, id, and retry', () => {
    const frames: ParsedSseFrame[] = [];
    const parser = createSseParser((f) => frames.push(f));

    parser.feed('id: evt-1\r\nevent: progress\r\nretry: 1500\r\ndata: {"step":');
    parser.feed('"plan"}\r\n\r\nevent: ping\ndata: {}\n\n');
    parser.feed('data: line1\ndata: line2\n\n');
    parser.end();

    expect(frames).toHaveLength(3);
    expect(frames[0]).toEqual({
      id: 'evt-1',
      event: 'progress',
      data: '{"step":"plan"}',
      retry: 1500,
    });
    expect(frames[1].event).toBe('ping');
    expect(frames[2].data).toBe('line1\nline2');
  });
});

describe('connectSseStream', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    registerAuthTokenGetter(null);
  });

  it('replays mock research stream through parser and tracks ping + completion', async () => {
    const events: TypedSseEvent[] = [];
    let pingCount = 0;
    let completed = false;

    await connectSseStream({
      path: '/research/RELIANCE.NS',
      method: 'POST',
      mockKind: 'research',
      mockDelayMs: 5,
      onEvent: (evt) => events.push(evt),
      onPing: () => {
        pingCount += 1;
      },
      onComplete: () => {
        completed = true;
      },
    });

    expect(completed).toBe(true);
    expect(pingCount).toBe(1);
    expect(events.map((e) => e.event)).toEqual([
      'progress',
      'progress',
      'blocked',
      'progress',
      'claim',
      'done',
    ]);
  });

  it('cancels mock stream cleanly via AbortController', async () => {
    const controller = new AbortController();
    const events: TypedSseEvent[] = [];
    let status: string | undefined;

    const promise = connectSseStream({
      path: '/debates/deb-1/stream',
      mockKind: 'debate',
      mockDelayMs: 30,
      signal: controller.signal,
      onEvent: (evt) => {
        events.push(evt);
        controller.abort();
      },
      onStatusChange: (s) => {
        status = s;
      },
    });

    await promise;
    expect(events.length).toBe(1);
    expect(status).toBe('aborted');
  });

  it('sends Authorization header and reconnects on stream drop when mocking fetch', async () => {
    registerAuthTokenGetter(() => 'secret-jwt-123');
    const encoder = new TextEncoder();

    const firstBody = new ReadableStream<Uint8Array>({
      start(c) {
        c.enqueue(encoder.encode('id: r1\nevent: round\ndata: {"n":1}\n\n'));
        c.close();
      },
    });
    const secondBody = new ReadableStream<Uint8Array>({
      start(c) {
        c.enqueue(encoder.encode('id: r2\nevent: done\ndata: {"debate_id":"d1"}\n\n'));
        c.close();
      },
    });

    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response(firstBody, { status: 200 }))
      .mockResolvedValueOnce(new Response(secondBody, { status: 200 }));

    vi.stubGlobal('fetch', fetchMock);

    // Bypass IS_MOCK_MODE by omitting mockKind
    const received: TypedSseEvent[] = [];
    let completed = false;
    await connectSseStream({
      path: '/debates/d1/stream',
      retryBaseMs: 5,
      onEvent: (e) => received.push(e),
      onComplete: () => {
        completed = true;
      },
    });

    expect(completed).toBe(true);
    expect(fetchMock).toHaveBeenCalledTimes(2);

    const firstHeaders = fetchMock.mock.calls[0][1].headers as Headers;
    expect(firstHeaders.get('Authorization')).toBe('Bearer secret-jwt-123');

    const secondHeaders = fetchMock.mock.calls[1][1].headers as Headers;
    expect(secondHeaders.get('Last-Event-ID')).toBe('r1');
    expect(received.map((r) => r.event)).toEqual(['round', 'done']);
  });
});
