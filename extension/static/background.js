// Vouch's service worker. It does one thing: when the icon is clicked, it opens
// the side panel beside that tab. The panel then asks Chrome for the tab's
// address, which the click has just made visible (the activeTab permission).

chrome.runtime.onInstalled.addListener(({ reason }) => {
  if (reason === "install") {
    const site = chrome.runtime.getManifest().homepage_url;
    if (site) chrome.tabs.create({ url: `${site}/extension?installed=1` });
  }
});

chrome.action.onClicked.addListener((tab) => {
  if (tab.id === undefined) return;
  // Both calls are made inside the click itself, without awaiting anything
  // first: Chrome only opens a side panel in direct response to a user's action.
  // Each tab gets its own panel, so each store gets its own conversation.
  // Setting the same path again leaves an open panel as it is.
  chrome.sidePanel.setOptions({ tabId: tab.id, path: `panel.html?tab=${tab.id}`, enabled: true });
  chrome.sidePanel.open({ tabId: tab.id });
  // A panel that is already open looks at the tab again (it may have moved to another site).
  chrome.runtime.sendMessage({ type: "vouch:clicked", tabId: tab.id }).catch(() => undefined);
});
