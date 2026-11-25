const assert = require('node:assert/strict');
const { test } = require('node:test');
const { checkVariant } = require('../verify-jit-signing.cjs');

const writable = 'ohos.permission.kernel.ALLOW_WRITABLE_CODE_MEMORY';
// A system-engine grant alone must never qualify a LibJS signing profile.
const systemEngine = 'ohos.permission.kernel.ALLOW_EXECUTABLE_FORT_MEMORY';
const supported = ['2in1', 'tablet'];
const mobile = [...supported, 'phone'];

function check(variant, allowed, requested, deviceTypes) {
    return checkVariant(variant, { acls: { 'allowed-acls': allowed } }, {
        app: { bundleName: 'moe.kiwi.ladybird' },
        module: { deviceTypes, requestPermissions: requested.map(name => ({ name })) },
    });
}

test('默认签名和普通手机包省略 JIT 权限', () => {
    assert.equal(check(false, [], [], mobile).declared, false);
    assert.throws(() => check(false, [writable], [writable], mobile), /权限声明/);
});

test('自带引擎的授权变体只面向 2in1 和平板', () => {
    assert.equal(check(true, [writable], [writable], supported).granted, true);
    assert.throws(() => check(true, [writable], [writable], mobile), /2in1/);
    assert.throws(() => check(true, [writable], [], supported), /权限声明/);
});

test('系统引擎 ACL 和 JitFort 权限无法替代自带引擎授权', () => {
    assert.throws(() => check(true, [systemEngine], [writable], supported), /未授权/);
    assert.throws(() => check(true, [writable], [systemEngine, writable], supported), /JitFort/);
});
