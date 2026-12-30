HandDeck's test plugin (com.handdeck.test.sdPlugin) for the test bench (tests/test_bench.py, #88).

It is a real Stream Deck plugin made with Elgato's own Stream Deck SDK (@elgato/streamdeck 3.0.9, MIT): the test
bench runs it with Node.js against HandDeck's plugin host, so HandDeck is checked against the SDK plugins use.
bin/plugin.js is src/plugin.js bundled with the SDK (esbuild, minified, Node 20+):

    npm install @elgato/streamdeck@3.0.9 esbuild
    npx esbuild src/plugin.js --bundle --minify --platform=node --format=esm --target=node20 \
        --outfile=com.handdeck.test.sdPlugin/bin/plugin.js \
        --banner:js="import { createRequire as __cr } from 'node:module'; const require = __cr(import.meta.url);"

The licences of the bundled packages: com.handdeck.test.sdPlugin/LICENSES.txt.
