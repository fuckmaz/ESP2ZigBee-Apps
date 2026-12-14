// Apply the Home Assistant display name to both bundled UIs, including onboarding.
// Preserve lowercase package names, API keys, MQTT topics and links.
const fs = require("node:fs");
const path = require("node:path");
const zlib = require("node:zlib");

for (const pkg of ["zigbee2mqtt-windfront", "zigbee2mqtt-frontend"]) {
    const root = path.join(path.dirname(require.resolve(pkg)), "dist");
    for (const entry of fs.readdirSync(root, {recursive: true})) {
        if (!/\.(html|js|webmanifest)$/.test(entry)) continue;
        const file = path.join(root, entry);
        const source = fs.readFileSync(file, "utf8");
        const branded = source.replace(/(?<![\w/])Zigbee2MQTT\b/g, "ESP2ZigBee")
            .replace(/("short_name":\s*)"Z2M"/g, '$1"ESP2ZigBee"');
        if (source === branded) continue;
        fs.writeFileSync(file, branded);
        // Keep precompressed responses consistent with the uncompressed files.
        if (fs.existsSync(file + ".br")) {
            fs.writeFileSync(file + ".br", zlib.brotliCompressSync(branded, {
                params: {[zlib.constants.BROTLI_PARAM_QUALITY]: 5},
            }));
        }
        if (fs.existsSync(file + ".gz")) fs.writeFileSync(file + ".gz", zlib.gzipSync(branded));
    }
}

const onboarding = path.join(path.dirname(require.resolve("zigbee2mqtt-windfront")), "dist/onboarding");
if (!fs.readFileSync(path.join(onboarding, "index.html"), "utf8").includes("ESP2ZigBee Onboarding")) {
    throw new Error("Check the onboarding title in the upstream frontend");
}
