// HandDeck's test plugin, made with Elgato's own Stream Deck SDK (@elgato/streamdeck, MIT): what HandDeck's test
// bench runs to check that a real plugin works with HandDeck's plugin host.
import streamDeck, { SingletonAction } from "@elgato/streamdeck";

class Counter extends SingletonAction {
  manifestId = "com.handdeck.test.counter";
  async onWillAppear(ev) {
    const n = (ev.payload.settings && ev.payload.settings.count) || 0;
    await ev.action.setTitle("N " + n);
  }
  async onKeyDown(ev) {
    const n = ((ev.payload.settings && ev.payload.settings.count) || 0) + 1;
    await ev.action.setSettings({ count: n });
    await ev.action.setTitle("N " + n);
    await ev.action.showOk();
  }
  async onKeyUp(ev) {
    const svg = '<svg xmlns="http://www.w3.org/2000/svg" width="144" height="144"><rect width="144" height="144" fill="#1a6"/></svg>';
    await ev.action.setImage("data:image/svg+xml;charset=utf8," + encodeURIComponent(svg));
  }
  async onSendToPlugin(ev) {
    if (ev.payload && ev.payload.ask === "echo") {
      await streamDeck.ui.sendToPropertyInspector({ echo: "hello from the plugin", context: ev.action.id });
    }
  }
  async onDidReceiveSettings(ev) {
    await ev.action.setTitle("S " + ((ev.payload.settings && ev.payload.settings.count) || 0));
  }
}

class Toggle extends SingletonAction {
  manifestId = "com.handdeck.test.toggle";
  async onKeyUp(ev) {
    streamDeck.logger.info("toggle key up, state was " + ev.payload.state);
  }
}

streamDeck.actions.registerAction(new Counter());
streamDeck.actions.registerAction(new Toggle());
streamDeck.settings.getGlobalSettings().then((g) => streamDeck.settings.setGlobalSettings({ runs: ((g && g.runs) || 0) + 1 }));
streamDeck.connect();
