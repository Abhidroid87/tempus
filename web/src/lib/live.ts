import { getKey } from "../api";

// Live updates: the API streams a version number (server-sent events) that moves whenever anything
// changes, from this browser, the phone or the AI. fetch() instead of EventSource so the key header
// can be sent. Reconnects on its own; calls onChange (debounced) when the version moves.
export function subscribeLive(onChange: () => void): () => void {
  let stopped = false;
  let last = -1;
  let timer: ReturnType<typeof setTimeout> | undefined;
  const ctl = new AbortController();
  const fire = () => { clearTimeout(timer); timer = setTimeout(onChange, 400); };
  (async () => {
    while (!stopped) {
      try {
        const res = await fetch(`/v1/events?after=${Math.max(0, last)}`, { headers: { "X-Tempus-Key": getKey() }, signal: ctl.signal });
        if (!res.ok || !res.body) throw new Error(String(res.status));
        const reader = res.body.getReader();
        const dec = new TextDecoder();
        let buf = "";
        for (;;) {
          const { value, done } = await reader.read();
          if (done) break;
          buf += dec.decode(value, { stream: true });
          let i;
          while ((i = buf.indexOf("\n\n")) >= 0) {
            const m = buf.slice(0, i).match(/^data: (\d+)/m);
            buf = buf.slice(i + 2);
            if (!m) continue;
            const v = Number(m[1]);
            if (last >= 0 && v !== last) fire();
            last = v;
          }
        }
      } catch { /* offline or API restarting */ }
      if (!stopped) await new Promise((r) => setTimeout(r, 5000));
    }
  })();
  return () => { stopped = true; clearTimeout(timer); ctl.abort(); };
}
