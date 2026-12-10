import { useCallback, useEffect, useRef, useState } from 'react';
import {
  connectSseStream,
  MockStreamKind,
  SseConnectionStatus,
  TypedSseEvent,
} from '@/lib/sse';

export interface UseSseStreamOptions<TEvent extends TypedSseEvent> {
  mockKind?: MockStreamKind;
  mockDelayMs?: number;
  maxRetries?: number;
  onEvent?: (event: TEvent) => void;
}

export interface StartStreamParams {
  path: string;
  method?: 'GET' | 'POST';
  body?: unknown;
  mockKind?: MockStreamKind;
}

export function useSseStream<TEvent extends TypedSseEvent = TypedSseEvent>(
  options: UseSseStreamOptions<TEvent> = {}
) {
  const [status, setStatus] = useState<SseConnectionStatus>('idle');
  const [events, setEvents] = useState<TEvent[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [lastPingAt, setLastPingAt] = useState<string | null>(null);
  const controllerRef = useRef<AbortController | null>(null);
  const onEventRef = useRef(options.onEvent);

  useEffect(() => {
    onEventRef.current = options.onEvent;
  }, [options.onEvent]);

  const stop = useCallback(() => {
    if (controllerRef.current) {
      controllerRef.current.abort();
      controllerRef.current = null;
    }
  }, []);

  const reset = useCallback(() => {
    stop();
    setEvents([]);
    setError(null);
    setStatus('idle');
    setLastPingAt(null);
  }, [stop]);

  const start = useCallback(
    (params: StartStreamParams) => {
      stop();
      const controller = new AbortController();
      controllerRef.current = controller;
      setEvents([]);
      setError(null);

      void connectSseStream<TEvent>({
        path: params.path,
        method: params.method,
        body: params.body,
        mockKind: params.mockKind ?? options.mockKind,
        mockDelayMs: options.mockDelayMs,
        maxRetries: options.maxRetries ?? 3,
        signal: controller.signal,
        onStatusChange: setStatus,
        onPing: () => setLastPingAt(new Date().toISOString()),
        onEvent: (evt) => {
          setEvents((prev) => [...prev, evt]);
          onEventRef.current?.(evt);
        },
        onError: (err) => setError(err.message),
      });
    },
    [options.maxRetries, options.mockDelayMs, options.mockKind, stop]
  );

  useEffect(() => {
    return () => {
      controllerRef.current?.abort();
    };
  }, []);

  return {
    status,
    events,
    error,
    lastPingAt,
    isStreaming: status === 'connecting' || status === 'streaming' || status === 'reconnecting',
    start,
    stop,
    reset,
  };
}
