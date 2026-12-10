// fetch_vpk.mjs OUT: download game/dota/maps/dota.vpk of Dota 2's public branch (app 570, depot 373301) to OUT.
//
// Anonymous Steam logins cannot read the game's depots, so this logs on with a Steam account that has Dota 2 (free)
// in its library: STEAM_REFRESH_TOKEN (env) is that account's refresh token (steam-user's
// LoginSession.refreshToken). It prints no account name. It uses its own logonID, so the account's other sessions stay
// logged on. Needs steam-user (npm install steam-user@5.3.0).
import fs from 'node:fs';
import SteamUser from 'steam-user';

const APP = 570, DEPOT = 373301, FILE = 'game/dota/maps/dota.vpk';
const out = process.argv[2];
const token = process.env.STEAM_REFRESH_TOKEN;
if (!out || !token) { console.error('usage: STEAM_REFRESH_TOKEN=... node fetch_vpk.mjs OUT'); process.exit(2); }

const u = new SteamUser({ autoRelogin: false, enablePicsCache: false });
const fail = (e) => { console.error('fetch_vpk:', e && e.message ? e.message : e); u.logOff(); process.exit(1); };
setTimeout(() => fail('timed out'), 20 * 60 * 1000).unref();
u.on('error', fail);
u.on('loggedOn', async () => {
  try {
    const { apps } = await u.getProductInfo([APP], [], true);
    const gid = apps[APP]?.appinfo?.depots?.[DEPOT]?.manifests?.public?.gid;
    if (!gid) throw new Error(`no public manifest for depot ${DEPOT}`);
    const { manifest } = await u.getManifest(APP, DEPOT, gid, 'public');
    const f = manifest.files.find((x) => x.filename.replace(/\\/g, '/').toLowerCase() === FILE);
    if (!f) throw new Error(`${FILE} not in depot ${DEPOT} manifest ${gid}`);
    await u.downloadFile(APP, DEPOT, f, out);
    const n = fs.statSync(out).size;
    if (n !== Number(f.size)) throw new Error(`size ${n} != ${f.size}`);
    console.log(`fetch_vpk: ${FILE} (depot ${DEPOT} manifest ${gid}) ${n} bytes -> ${out}`);
    u.logOff();
    process.exit(0);
  } catch (e) { fail(e); }
});
u.logOn({ refreshToken: token, logonID: 0x4c48 });
