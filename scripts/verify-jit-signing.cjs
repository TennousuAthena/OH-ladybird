const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { execFileSync } = require('node:child_process');

const permission = 'ohos.permission.kernel.ALLOW_WRITABLE_CODE_MEMORY';
const bundle = 'moe.kiwi.ladybird';
const studio = '/Applications/DevEco-Studio.app/Contents';

function profileForProduct(buildProfile) {
    const json5 = require(process.env.OH_LADYBIRD_JSON5_MODULE || studio + '/tools/hvigor/hvigor-ohos-plugin/node_modules/json5');
    let app;
    try {
        app = json5.parse(fs.readFileSync(buildProfile, 'utf8')).app;
    } catch {
        throw new Error('无法读取签名构建配置');
    }
    const products = app.products.filter(product => product.name === 'default');
    const configs = app.signingConfigs.filter(config => products.length === 1 && config.name === products[0].signingConfig);
    if (configs.length !== 1 || !path.isAbsolute(configs[0].material.profile))
        throw new Error('default 产品必须指向唯一签名配置并使用绝对 profile 路径');
    return configs[0].material.profile;
}

function readProfile(filename) {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'ohlb-profile-'));
    try {
        const result = path.join(dir, 'result.json');
        const sdk = process.env.OHOS_SDK_ROOT || studio + '/sdk/default/openharmony';
        const java = process.env.JAVA_HOME || studio + '/jbr/Contents/Home';
        execFileSync(path.join(java, 'bin/java'), ['-jar', path.join(sdk, 'toolchains/lib/hap-sign-tool.jar'),
            'verify-profile', '-inFile', filename, '-outFile', result], { stdio: 'ignore' });
        const verified = JSON.parse(fs.readFileSync(result, 'utf8'));
        if (verified.verifiedPassed !== true || verified.content['bundle-info']['bundle-name'] !== bundle)
            throw new Error('profile 验证或包名匹配失败');
        return verified.content;
    } finally {
        fs.rmSync(dir, { recursive: true, force: true });
    }
}

function checkVariant(variant, profile, manifest) {
    const granted = (profile.acls?.['allowed-acls'] || []).includes(permission);
    if (variant && !granted)
        throw new Error('当前签名 profile 未授权 JIT 所需 ACL');
    let declared = null;
    if (manifest) {
        const permissions = (manifest.module.requestPermissions || []).map(entry => entry.name);
        // LibJS uses the ACL for an application's own engine. This variant does not use the JitFort interface.
        if (permissions.includes('ohos.permission.kernel.ALLOW_EXECUTABLE_FORT_MEMORY') || permissions.includes('ohos.permission.kernel.ALLOW_USE_JITFORT_INTERFACE'))
            throw new Error('LibJS 变体清单含无关的 JitFort 权限');
        declared = permissions.includes(permission);
        const devices = new Set(manifest.module.deviceTypes);
        if (variant && (devices.size !== 2 || !devices.has('2in1') || !devices.has('tablet')))
            throw new Error('LibJS 授权包只支持 2in1 和平板');
        if (manifest.app.bundleName !== bundle || declared !== variant)
            throw new Error('签名包的包名或权限声明与选定变体不符');
    }
    return { bundle, variant, granted, declared };
}

if (require.main === module) {
    try {
        const [mode, input, hap] = process.argv.slice(2);
        if (!input || !['configure', 'package'].includes(mode) || (mode === 'package' && !hap))
            throw new Error('用法：configure 构建签名配置，或 package 已验签的内嵌profile 签名HAP');
        const variant = mode === 'configure' || Boolean(process.env.OH_LADYBIRD_JIT_SIGNING_PROFILE);
        const profile = readProfile(mode === 'configure' ? profileForProduct(input) : input);
        const manifest = mode === 'package' ? JSON.parse(execFileSync('unzip', ['-p', hap, 'module.json'], { encoding: 'utf8' })) : null;
        console.log(JSON.stringify(checkVariant(variant, profile, manifest)));
    } catch (error) {
        console.error(error.message);
        process.exitCode = 1;
    }
}

module.exports = { checkVariant, profileForProduct, readProfile };
