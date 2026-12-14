// NoticeX Background Service Worker for Notifications
self.addEventListener('install', (event) => {
  event.waitUntil(self.skipWaiting());
});

self.addEventListener('activate', (event) => {
  event.waitUntil(self.clients.claim());
});

self.addEventListener('push', (event) => {
  let data = {};
  try {
    data = event.data ? event.data.json() : {};
  } catch {
    data = {};
  }

  const title = data.title || 'NoticeX: New Campus Notice';
  const body = data.body || 'A new notice or deadline has arrived.';
  const options = {
    body,
    icon: '/favicon.svg',
    badge: '/favicon.svg',
    tag: data.tag || 'noticex-alert',
    renotify: true,
    data: {
      url: data.url || '/'
    }
  };

  event.waitUntil((async () => {
    const windowClients = await self.clients.matchAll({
      type: 'window',
      includeUncontrolled: true
    });
    const visibleClient = windowClients.find((client) => client.visibilityState === 'visible');

    // If NoticeX is open on screen, let the page show its own in-app toast
    // and play its chime instead of showing a duplicate system notification.
    if (visibleClient) {
      try {
        visibleClient.postMessage({
          type: 'noticex-push',
          payload: {
            title,
            body,
            tag: options.tag,
            url: options.data.url,
            noticeId: data.noticeId || data.notice_id || ''
          }
        });
        return;
      } catch {
        // Fall through to the system notification if messaging fails.
      }
    }

    await self.registration.showNotification(title, options);
  })());
});

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const targetUrl = new URL(
    event.notification.data?.url || '/',
    self.registration.scope
  ).href;

  event.waitUntil((async () => {
    const windowClients = await self.clients.matchAll({
      type: 'window',
      includeUncontrolled: true
    });
    const origin = new URL(self.registration.scope).origin;

    for (const client of windowClients) {
      if (new URL(client.url).origin === origin && 'focus' in client) {
        await client.focus();
        if ('navigate' in client) {
          try {
            await client.navigate(targetUrl);
          } catch {
            // Focusing the existing tab is enough if navigation is blocked.
          }
        }
        return;
      }
    }

    if (self.clients.openWindow) {
      await self.clients.openWindow(targetUrl);
    }
  })());
});
