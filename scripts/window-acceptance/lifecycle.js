function observeLifecycle(readyKey, documentId) {
    let sequence = 0;
    function record(event) {
        const bytes = crypto.getRandomValues(new Uint8Array(16));
        const runId = Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join('');
        const entry = performance.getEntriesByType?.('navigation')?.[0];
        const result = {runId, readyKey, documentId, sequence: sequence++, event: event.type,
            visibility: document.visibilityState, navigation: entry?.type ?? null,
            persisted: event.persisted ?? null};
        fetch('/results/' + runId, {method: 'POST', keepalive: true,
            headers: {'Content-Type': 'application/json'}, body: JSON.stringify(result)}).catch(() => {});
    }
    record({type: 'document-start'});
    window.addEventListener('pageshow', record);
    window.addEventListener('pagehide', record);
    document.addEventListener('visibilitychange', record);
}
