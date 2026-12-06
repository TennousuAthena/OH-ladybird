// Prints "yes" or "no": does the signing profile of this build configuration allow a restricted (ACL) permission?
// Declaring such a permission without that allowance makes the system refuse to install the HAP.
const { profileForProduct, readProfile } = require('./verify-jit-signing.cjs');

try {
    const [buildProfile, permission] = process.argv.slice(2);
    if (!buildProfile || !permission)
        throw new Error('用法：signing-profile-allows.cjs 签名构建配置 权限名');
    const profile = readProfile(profileForProduct(buildProfile));
    console.log((profile.acls?.['allowed-acls'] || []).includes(permission) ? 'yes' : 'no');
} catch (error) {
    console.error(error.message);
    process.exitCode = 1;
}
