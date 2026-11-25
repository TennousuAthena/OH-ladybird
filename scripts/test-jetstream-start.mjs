import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import vm from 'node:vm';

const output = mkdtempSync(path.join(tmpdir(), 'jetstream-start-'));
try {
    const page = execFileSync('python3', ['scripts/prepare-browserbench-run.py', '--source',
        '.local/src/ohos-browserbench-webkit/Websites/browserbench.org', '--suite', 'JetStream2.2',
        '--directory', output], {encoding: 'utf8'}).trim();
    const html = readFileSync(path.join(output, page), 'utf8');
    const initialize = html.split('<script>').slice(1).map(block => block.split('</script>')[0])
        .find(script => script.includes('async function initialize()'));
    const launcher = readFileSync(path.join(output, path.dirname(page), 'browserbench-result.js'), 'utf8');
    const runId = page.split('/')[1];
    const runDirectory = path.join(output, runId);
    const pending = JSON.parse(readFileSync(path.join(runDirectory, 'start-state.json')));
    assert.deepEqual(pending, {runId, suite: 'JetStream2.2', ready: false});
    const gate = readFileSync(path.join(runDirectory, 'benchmark-launcher.html'), 'utf8')
        .split('<script type="module">')[1].split('</script>')[0];
    for (const scenario of ['confirmed', 'other-run', 'timeout']) {
        const button = {}, status = {};
        let elapsed = 0, destination;
        const location = {pathname: '/' + runId + '/benchmark-launcher.html', search: '?suite=JetStream2.2',
            replace(url) { destination = url; }};
        vm.runInNewContext(gate, {document: {querySelector: selector => selector === 'button' ? button : status},
            URLSearchParams, location, performance: {now: () => elapsed},
            setTimeout(callback, delay) { elapsed += delay; callback(); },
            fetch: async () => ({ok: true, json: async () => ({...pending,
                runId: scenario === 'other-run' ? 'other' : runId, ready: scenario !== 'timeout' && elapsed >= 1600})})});
        await button.onclick();
        assert.equal(destination, scenario === 'confirmed' ? 'JetStream2.2/index.html' : undefined);
        if (scenario === 'confirmed') assert.equal(elapsed, 1600);
        else assert.match(status.textContent, /停止/);
    }
    for (const scenario of ['early-load', 'late-load', 'resource-error']) {
        const events = new EventTarget();
        let clicks = 0;
        let resolveResources, rejectResources;
        const resources = new Promise((resolve, reject) => { resolveResources = resolve; rejectResources = reject; });
        const button = {click() { clicks++; }};
        const status = {classList: {remove() {}, add() {}}};
        const context = vm.createContext({window: events, Event, location: {pathname: page},
            JetStream: {initialize: () => resources}, document: {
                querySelector: selector => selector === '#status a.button' ? button : status,
                getElementById: () => status,
            }, MutationObserver: class { observe() {} }});
        vm.runInContext(initialize, context);
        vm.runInContext(launcher, context);
        const initialized = vm.runInContext('initialize()', context);
        if (scenario !== 'late-load') events.dispatchEvent(new Event('load'));
        assert.equal(clicks, 0);
        if (scenario === 'resource-error') rejectResources(new Error('resource unavailable'));
        else resolveResources();
        await initialized;
        if (scenario === 'late-load') events.dispatchEvent(new Event('load'));
        assert.equal(clicks, scenario === 'resource-error' ? 0 : 1, scenario);
    }
    console.log('JetStream 提前 load、延后 load、资源失败三种入口时序通过');
} finally {
    rmSync(output, {recursive: true, force: true});
}
