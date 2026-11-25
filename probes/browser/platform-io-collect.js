(() => {
    const download = element('download');
    const picker = element('picker');
    const sensors = element('permissions');
    const site = element('site');
    const finish = element('finish');
    for (const child of document.body.children) child.hidden = true;
    const title = document.createElement('h1');
    title.textContent = 'File acceptance ' + token.slice(0, 6);
    const button = document.createElement('button');
    button.style.cssText = 'font-size:28px;margin:2rem;padding:1rem';
    document.body.append(title, button);
    const steps = ['Download first', 'Download copy', 'Cancel picker', 'Select sample', 'Check sensors', 'Check notification', 'Submit results'];
    let step = 0;
    function next() {
        button.textContent = steps[++step] || 'Submitted';
        button.disabled = step >= steps.length;
    }
    const selected = picker.onchange;
    picker.onchange = async event => {
        await selected(event);
        if (step === 3) next();
    };
    picker.oncancel = () => {
        record('cancel', 'cancel');
        if (step === 2) next();
    };
    button.textContent = steps[0];
    button.onclick = async () => {
        button.disabled = true;
        if (step < 2) { download.click(); next(); }
        else if (step < 4) picker.click();
        else if (step === 4) { await sensors.onclick(); next(); }
        else if (step === 5) { await site.onclick(); next(); }
        else {
            for (let attempt = 0; !results.location && attempt < 24; ++attempt)
                await new Promise(resolve => setTimeout(resolve, 500));
            await finish.onclick();
            next();
        }
    };
})();
