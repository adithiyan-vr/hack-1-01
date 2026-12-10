import { API_V1_BASE, api, getAccessToken, shouldUseMocks } from '@/lib/api';
import { runMockShock } from '@/lib/mockEngine';
import sseStreamsMock from '@/mocks/sseStreams.json';
import { ApiError, DebateSseEvent, ResearchSseEvent, ShockPreset, ShockSseEvent } from '@/types/api';

export type MockStreamKind = 'research' | 'debate' | 'shock';

export interface ParsedSseFrame {
  id?: string;
  event: string;
  data: string;
  retry?: number;
}

export interface TypedSseEvent<TData = unknown> {
  id?: string;
  event: string;
  data: TData;
  raw: string;
}

export interface SseConnectOptions<TEvent extends TypedSseEvent = TypedSseEvent> {
  path: string;
  method?: 'GET' | 'POST';
  body?: unknown;
  mockKind?: MockStreamKind;
  mockDelayMs?: number;
  maxRetries?: number;
  retryBaseMs?: number;
  signal?: AbortSignal;
  onEvent: (evt: TEvent) => void;
  onPing?: () => void;
  onStatusChange?: (status: SseConnectionStatus) => void;
  onError?: (err: Error) => void;
  onComplete?: () => void;
}

export type SseConnectionStatus =
  | 'idle'
  | 'connecting'
  | 'streaming'
  | 'reconnecting'
  | 'completed'
  | 'error'
  | 'aborted';

/**
 * Stateful incremental SSE parser handling multi-chunk UTF-8 frames,
 * CRLF/LF line breaks, multi-line `data:` fields, `id:`, and `retry:`.
 */
export function createSseParser(onFrame: (frame: ParsedSseFrame) => void) {
  let buffer = '';
  let currentEvent = 'message';
  let currentId: string | undefined;
  let currentRetry: number | undefined;
  let dataLines: string[] = [];

  const flushFrame = () => {
    if (dataLines.length === 0 && currentEvent === 'message' && currentId === undefined) {
      return;
    }
    onFrame({
      id: currentId,
      event: currentEvent || 'message',
      data: dataLines.join('\n'),
      retry: currentRetry,
    });
    currentEvent = 'message';
    currentId = undefined;
    currentRetry = undefined;
    dataLines = [];
  };

  return {
    feed(chunk: string) {
      buffer += chunk.replace(/\r\n/g, '\n').replace(/\r/g, '\n');
      let newlineIdx = buffer.indexOf('\n');
      while (newlineIdx !== -1) {
        const line = buffer.slice(0, newlineIdx);
        buffer = buffer.slice(newlineIdx + 1);

        if (line === '') {
          flushFrame();
        } else if (!line.startsWith(':')) {
          const colonIdx = line.indexOf(':');
          const field = colonIdx === -1 ? line : line.slice(0, colonIdx);
          const rawValue = colonIdx === -1 ? '' : line.slice(colonIdx + 1);
          const value = rawValue.startsWith(' ') ? rawValue.slice(1) : rawValue;

          if (field === 'event') {
            currentEvent = value || 'message';
          } else if (field === 'data') {
            dataLines.push(value);
          } else if (field === 'id') {
            currentId = value;
          } else if (field === 'retry') {
            const parsed = Number.parseInt(value, 10);
            if (!Number.isNaN(parsed) && parsed >= 0) {
              currentRetry = parsed;
            }
          }
        }
        newlineIdx = buffer.indexOf('\n');
      }
    },
    end() {
      if (buffer.length > 0) {
        this.feed('\n');
      }
      flushFrame();
    },
  };
}

function buildMockFrames(
  kind: MockStreamKind,
  path: string,
  body?: unknown
): Array<{ event: string; data: unknown }> {
  if (kind === 'research') {
    const rawTicker = decodeURIComponent(path.split('/').pop() || 'RELIANCE.NS');
    const report = api.ensureMockReportForTicker(rawTicker);
    const baseFrames = sseStreamsMock.research as Array<{ event: string; data: unknown }>;
    return baseFrames.map((f) =>
      f.event === 'done'
        ? { event: 'done', data: { report_id: report.id, citation_score: report.citation_score } }
        : f
    );
  }

  if (kind === 'shock') {
    const payload = (body || {}) as { preset?: ShockPreset; text?: string; url?: string };
    const shock = runMockShock({ preset: payload.preset, text: payload.text || payload.url });
    const frames: Array<{ event: string; data: unknown }> = [
      {
        event: 'classified',
        data: { type: shock.classification, confidence: shock.confidence },
      },
      {
        event: 'progress',
        data: { step: 'verify', label: 'Scanning for injection and verifying across trusted domains' },
      },
      {
        event: 'verification',
        data: shock.verification,
      },
    ];
    if (shock.blocked) {
      frames.push({ event: 'blocked', data: shock.blocked });
    }
    frames.push(
      { event: 'diff', data: shock.diff },
      { event: 'explanation', data: { text: shock.explanation } },
      { event: 'done', data: { shock_id: shock.id, state_changed: shock.state_changed } }
    );
    return frames;
  }

  return sseStreamsMock[kind] as Array<{ event: string; data: unknown }>;
}

/**
 * Builds an authentic ReadableStream of UTF-8 SSE wire bytes from mock fixtures
 * so mock mode exercises the exact same fetch-reader parser pipeline.
 */
export function createMockSseByteStream(
  kind: MockStreamKind,
  delayMs = 450,
  signal?: AbortSignal,
  path = '',
  body?: unknown
): ReadableStream<Uint8Array> {
  const frames = buildMockFrames(kind, path, body);
  const encoder = new TextEncoder();

  return new ReadableStream<Uint8Array>({
    async start(controller) {
      for (let i = 0; i < frames.length; i += 1) {
        if (signal?.aborted) {
          controller.close();
          return;
        }
        if (i > 0) {
          await new Promise<void>((resolve) => {
            const timer = setTimeout(resolve, delayMs);
            signal?.addEventListener(
              'abort',
              () => {
                clearTimeout(timer);
                resolve();
              },
              { once: true }
            );
          });
        }
        if (signal?.aborted) {
          controller.close();
          return;
        }
        const frame = frames[i];
        const wire = `id: ${kind}-${i + 1}\nevent: ${frame.event}\ndata: ${JSON.stringify(frame.data)}\n\n`;
        controller.enqueue(encoder.encode(wire));
      }
      controller.close();
    },
  });
}

function isNonRetryableStatus(status: number): boolean {
  return status === 400 || status === 401 || status === 403 || status === 404 || status === 422;
}

export async function connectSseStream<TEvent extends TypedSseEvent = TypedSseEvent>(
  options: SseConnectOptions<TEvent>
): Promise<void> {
  const {
    path,
    method = 'GET',
    body,
    mockKind,
    mockDelayMs = 420,
    maxRetries = 3,
    retryBaseMs = 800,
    signal,
    onEvent,
    onPing,
    onStatusChange,
    onError,
    onComplete,
  } = options;

  let attempt = 0;
  let lastEventId: string | undefined;
  let serverRetryMs: number | undefined;
  let doneReceived = false;

  while (attempt <= maxRetries) {
    if (signal?.aborted) {
      onStatusChange?.('aborted');
      return;
    }

    onStatusChange?.(attempt === 0 ? 'connecting' : 'reconnecting');

    try {
      let streamBody: ReadableStream<Uint8Array> | null = null;

      if (shouldUseMocks() && mockKind) {
        streamBody = createMockSseByteStream(mockKind, mockDelayMs, signal, path, body);
      } else {
        const token = await getAccessToken();
        const headers = new Headers({
          Accept: 'text/event-stream',
        });
        if (token) {
          headers.set('Authorization', `Bearer ${token}`);
        }
        if (lastEventId) {
          headers.set('Last-Event-ID', lastEventId);
        }
        if (body !== undefined) {
          headers.set('Content-Type', 'application/json');
        }

        const response = await fetch(`${API_V1_BASE}${path}`, {
          method,
          headers,
          body: body !== undefined ? JSON.stringify(body) : undefined,
          signal,
        });

        if (!response.ok) {
          const err = new ApiError(
            `SSE stream failed with HTTP ${response.status}`,
            response.status
          );
          if (isNonRetryableStatus(response.status)) {
            onStatusChange?.('error');
            onError?.(err);
            return;
          }
          throw err;
        }

        streamBody = response.body;
      }

      if (!streamBody) {
        throw new Error('ReadableStream body unavailable on SSE response');
      }

      onStatusChange?.('streaming');
      const reader = streamBody.getReader();
      const decoder = new TextDecoder('utf-8');

      let streamErrorMessage: string | null = null;
      const parser = createSseParser((frame) => {
        if (frame.id) lastEventId = frame.id;
        if (frame.retry !== undefined) serverRetryMs = frame.retry;

        if (frame.event === 'ping') {
          onPing?.();
          return;
        }

        let parsedData: unknown = frame.data;
        if (frame.data.length > 0) {
          try {
            parsedData = JSON.parse(frame.data);
          } catch {
            parsedData = frame.data;
          }
        } else {
          parsedData = {};
        }

        if (frame.event === 'done') {
          doneReceived = true;
        }
        if (frame.event === 'error' && parsedData && typeof parsedData === 'object') {
          const msg = (parsedData as { message?: string }).message;
          streamErrorMessage = msg || 'SSE stream reported an error';
        }

        onEvent({
          id: frame.id,
          event: frame.event,
          data: parsedData,
          raw: frame.data,
        } as TEvent);
      });

      while (true) {
        if (signal?.aborted) {
          await reader.cancel().catch(() => undefined);
          onStatusChange?.('aborted');
          return;
        }
        const { done, value } = await reader.read();
        if (done) break;
        if (value) {
          parser.feed(decoder.decode(value, { stream: true }));
        }
      }

      if (signal?.aborted) {
        onStatusChange?.('aborted');
        return;
      }

      parser.feed(decoder.decode());
      parser.end();

      if (streamErrorMessage) {
        onStatusChange?.('error');
        onError?.(new Error(streamErrorMessage));
        return;
      }

      if (doneReceived || (shouldUseMocks() && mockKind)) {
        onStatusChange?.('completed');
        onComplete?.();
        return;
      }

      // Stream closed without explicit `done` event -> treat as reconnectable drop unless exhausted
      throw new Error('SSE stream closed before completion');
    } catch (err) {
      if (signal?.aborted) {
        onStatusChange?.('aborted');
        return;
      }

      const errorObj = err instanceof Error ? err : new Error('Unknown SSE stream error');
      if (attempt >= maxRetries) {
        onStatusChange?.('error');
        onError?.(errorObj);
        return;
      }

      attempt += 1;
      const delay = serverRetryMs ?? retryBaseMs * Math.pow(2, attempt - 1);
      await new Promise<void>((resolve) => {
        const timer = setTimeout(resolve, delay);
        signal?.addEventListener(
          'abort',
          () => {
            clearTimeout(timer);
            resolve();
          },
          { once: true }
        );
      });
    }
  }
}

export type TypedResearchSse = TypedSseEvent & ResearchSseEvent;
export type TypedDebateSse = TypedSseEvent & DebateSseEvent;
export type TypedShockSse = TypedSseEvent & ShockSseEvent;
