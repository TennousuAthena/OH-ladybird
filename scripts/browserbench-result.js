window.addEventListener('load', () => {
    const [, runId, suite] = location.pathname.split('/');
    const find = selector => document.querySelector(selector);
    const configurations = {
        'Speedometer3.1': {start: '.start-tests-button', score: '#result-number'},
        'JetStream2.2': {start: '#status a.button', score: '#result-summary'},
        'MotionMark1.2': {start: '#intro button.landscape-orientation-check, button.landscape-orientation-check', score: '#results .score-container .score'}
    };
    const config = configurations[suite];
    if (!config || !/^[a-f0-9]{32}$/.test(runId)) return;
    const scoreNode = find(config.score);
    const complete = new MutationObserver(async () => {
        const finalScore = suite === 'JetStream2.2' ? find('#result-summary.done .score') : scoreNode;
        const scoreText = finalScore?.textContent.trim();
        if (!scoreText) return;
        complete.disconnect();
        const result = {runId, suite, scoreText, userAgent: navigator.userAgent,
            viewport: [innerWidth, innerHeight], dpr: devicePixelRatio};
        try {
            if (suite === 'Speedometer3.1') {
                const link = find('#download-classic-json');
                if (link?.getAttribute('href')) result.details = await (await fetch(link.href)).json();
            } else if (suite === 'JetStream2.2') {
                result.details = JSON.parse(JetStream.resultsJSON());
            } else {
                result.details = ['results-header', 'results-score', 'results-data'].map(id => find('#' + id).innerText);
            }
            result.score = Number.parseFloat(scoreText.replace(/,/g, ''));
            result.valid = Number.isFinite(result.score) && result.score > 0 && !!result.details;
        } catch (error) { result.valid = false; result.error = String(error); }
        const response = await fetch('/results/' + runId, {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(result)});
        document.title = response.ok ? suite + ' 已回传' : suite + ' 回传失败 ' + response.status;
    });
    complete.observe(scoreNode, {childList:true, subtree:true, characterData:true});
    const start = () => {
        const button = find(config.start);
        if (!button || button.disabled) return false;
        button.click();
        return true;
    };
    if (suite === 'JetStream2.2') {
        if (window.jetStreamInitialized) start();
        else window.addEventListener('jetstream-initialized', start, {once:true});
    } else if (!start()) {
        const ready = new MutationObserver(() => { if (start()) ready.disconnect(); });
        ready.observe(find('#status') || document.body, {childList:true, subtree:true, attributes:true});
    }
}, {once:true});
