import { useEffect, useMemo, useRef, useState } from 'react';
import './App.css';

const API_URL = 'http://127.0.0.1:5000';
const CATEGORIES = ['Academic', 'Events', 'General', 'Examination', 'Placements', 'Scholarships'];
const NAV_ITEMS = [
  { id: 'dashboard', icon: '⌂', label: 'Dashboard' },
  { id: 'notices', icon: '▤', label: 'All Notices' },
  { id: 'tasks', icon: '✓', label: 'My Tasks' },
];

function dateLabel(value) {
  if (!value) return 'Recently added';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return 'Recently added';
  return date.toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' });
}

function normalizeTitle(value) {
  return String(value || '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
}

function getNoticePriority(notice) {
  const title = String(notice.title || '').toLowerCase();
  const description = String(notice.description || '').toLowerCase();
  const text = `${title} ${description}`;
  let score = 35;
  const urgentWords = ['urgent', 'important', 'mandatory', 'compulsory', 'last date', 'deadline', 'final date', 'immediately', 'must submit'];
  const opportunityWords = ['placement', 'internship', 'scholarship', 'registration', 'exam', 'examination', 'submission', 'workshop', 'competition'];
  if (urgentWords.some((word) => text.includes(word))) score += 30;
  if (opportunityWords.some((word) => text.includes(word))) score += 15;
  if (['Examination', 'Placements', 'Scholarships'].includes(notice.category)) score += 15;
  if (notice.deadline) {
    const deadline = new Date(`${notice.deadline}T23:59:59`);
    const daysLeft = Math.ceil((deadline.getTime() - Date.now()) / 86400000);
    if (daysLeft < 0) score -= 10;
    else if (daysLeft <= 2) score += 25;
    else if (daysLeft <= 7) score += 15;
  }
  return Math.max(0, Math.min(100, score));
}

function getPriorityLabel(score) {
  if (score >= 75) return 'High priority';
  if (score >= 55) return 'Medium priority';
  return 'General update';
}

const REMINDER_PREFIX = 'noticex_reminder_';
const REMINDER_WINDOWS = [
  { id: '30m', ms: 30 * 60 * 1000, label: 'is due in less than 30 minutes' },
  { id: '2h', ms: 2 * 60 * 60 * 1000, label: 'is due within 2 hours' },
  { id: '24h', ms: 24 * 60 * 60 * 1000, label: 'is due within 24 hours' },
];

function toLocalDateKey(date) {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
}

function getTaskDeadline(task) {
  if (!task?.deadline) return null;
  const raw = task.deadlineAt || `${task.deadline}T23:59:59`;
  const deadline = new Date(raw);
  return Number.isNaN(deadline.getTime()) ? null : deadline;
}

function getReminderLabel(task, deadline, now) {
  const remaining = deadline.getTime() - now.getTime();
  if (remaining <= 0) return null;

  const todayKey = toLocalDateKey(now);
  const tomorrow = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1);
  const tomorrowKey = toLocalDateKey(tomorrow);

  if (remaining <= REMINDER_WINDOWS[0].ms) return REMINDER_WINDOWS[0].label;
  if (remaining <= REMINDER_WINDOWS[1].ms) return REMINDER_WINDOWS[1].label;
  if (remaining <= REMINDER_WINDOWS[2].ms) {
    return task.deadline === todayKey ? 'is due today' : REMINDER_WINDOWS[2].label;
  }
  if (task.deadline === tomorrowKey) return 'is due tomorrow';
  if (task.deadline === todayKey) return 'is due today';
  return null;
}

function readReminderFlag(key) {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function writeReminderFlag(key, value) {
  try {
    localStorage.setItem(key, value);
    return true;
  } catch {
    return false;
  }
}

function removeReminderFlag(key) {
  try {
    localStorage.removeItem(key);
  } catch {
    // Storage may be unavailable; delivery should still be attempted.
  }
}

let notificationAudioContext = null;
let lastNotificationSoundAt = 0;

function canUseDesktopNotifications() {
  return typeof window !== 'undefined' && 'Notification' in window && Notification.permission === 'granted';
}

function unlockNotificationAudio() {
  if (typeof window === 'undefined') return;
  const AudioContextClass = window.AudioContext || window.webkitAudioContext;
  if (!AudioContextClass) return;
  try {
    if (!notificationAudioContext) notificationAudioContext = new AudioContextClass();
    if (notificationAudioContext.state === 'suspended') {
      notificationAudioContext.resume().catch(() => {});
    }
  } catch (error) {
    console.warn('[NoticeX] Notification audio could not be unlocked.', error);
  }
}

function playNotificationSound() {
  if (typeof window === 'undefined') return;
  const nowMs = Date.now();
  if (nowMs - lastNotificationSoundAt < 1200) return;
  lastNotificationSoundAt = nowMs;

  const AudioContextClass = window.AudioContext || window.webkitAudioContext;
  if (!AudioContextClass) return;

  try {
    if (!notificationAudioContext) notificationAudioContext = new AudioContextClass();
    const context = notificationAudioContext;
    if (context.state === 'suspended') {
      context.resume().catch(() => {});
    }

    const startAt = context.currentTime + 0.01;
    const notes = [
      { frequency: 880, offset: 0, duration: 0.12, volume: 0.14 },
      { frequency: 1174.66, offset: 0.14, duration: 0.16, volume: 0.11 },
    ];

    notes.forEach((note) => {
      const oscillator = context.createOscillator();
      const gain = context.createGain();
      oscillator.type = 'sine';
      oscillator.frequency.setValueAtTime(note.frequency, startAt + note.offset);
      gain.gain.setValueAtTime(0.0001, startAt + note.offset);
      gain.gain.exponentialRampToValueAtTime(note.volume, startAt + note.offset + 0.015);
      gain.gain.exponentialRampToValueAtTime(0.0001, startAt + note.offset + note.duration);
      oscillator.connect(gain);
      gain.connect(context.destination);
      oscillator.start(startAt + note.offset);
      oscillator.stop(startAt + note.offset + note.duration + 0.03);
    });
  } catch (error) {
    console.warn('[NoticeX] Notification sound could not be played.', error);
  }
}

function urlBase64ToUint8Array(base64String) {
  const padding = '='.repeat((4 - (base64String.length % 4)) % 4);
  const base64 = (base64String + padding).replace(/-/g, '+').replace(/_/g, '/');
  const rawData = window.atob(base64);
  const output = new Uint8Array(rawData.length);
  for (let index = 0; index < rawData.length; index += 1) {
    output[index] = rawData.charCodeAt(index);
  }
  return output;
}

async function showDesktopNotification(title, body, tag) {
  const options = {
    body,
    icon: '/favicon.svg',
    badge: '/favicon.svg',
    tag,
    renotify: false,
  };

  if ('serviceWorker' in navigator) {
    try {
      const registration = await navigator.serviceWorker.getRegistration();
      if (registration?.showNotification) {
        await registration.showNotification(title, options);
        return true;
      }
    } catch (error) {
      console.warn('[NoticeX] Service worker notification failed, using page notification.', error);
    }
  }

  try {
    const notification = new Notification(title, options);
    notification.onclick = () => {
      window.focus();
      notification.close();
    };
    return true;
  } catch (error) {
    console.error('[NoticeX] Desktop notification could not be displayed.', error);
    return false;
  }
}

function App() {
  const [page, setPage] = useState('dashboard');
  const [notices, setNotices] = useState([]);
  const [noticeChanges, setNoticeChanges] = useState([]);
  const [backendStatus, setBackendStatus] = useState('checking');
  const [noticeError, setNoticeError] = useState('');
  const [noticeSearch, setNoticeSearch] = useState('');
  const [filterCategory, setFilterCategory] = useState('All');
  const [expandedNoticeId, setExpandedNoticeId] = useState(null);
  const [selectedFile, setSelectedFile] = useState(null);
  const [pdfText, setPdfText] = useState('');
  const [noticeTitle, setNoticeTitle] = useState('');
  const [noticeDeadline, setNoticeDeadline] = useState('');
  const [selectedCategory, setSelectedCategory] = useState('General');
  const [uploadMessage, setUploadMessage] = useState('');
  const [isUploading, setIsUploading] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [showReview, setShowReview] = useState(false);
  const [uploadAnalysis, setUploadAnalysis] = useState(null);
  const [analysisBusy, setAnalysisBusy] = useState(false);
  const fileInputRef = useRef(null);

  const [tasks, setTasks] = useState(() => {
    try {
      const saved = JSON.parse(localStorage.getItem('noticex_tasks') || '[]');
      return Array.isArray(saved) ? saved : [];
    } catch {
      return [];
    }
  });
  const [taskTitle, setTaskTitle] = useState('');
  const [taskSubject, setTaskSubject] = useState('Academic');
  const [taskDeadline, setTaskDeadline] = useState('');
  const [taskPriority, setTaskPriority] = useState('Medium');
  const [taskDescription, setTaskDescription] = useState('');
  const [taskSourceNoticeTitle, setTaskSourceNoticeTitle] = useState('');
  const [taskFilter, setTaskFilter] = useState('All');
  const [reminderStatus, setReminderStatus] = useState(() => {
    if (typeof window === 'undefined' || !('Notification' in window)) return 'unsupported';
    return Notification.permission;
  });
  const [reminderError, setReminderError] = useState('');
  const [reminderBanner, setReminderBanner] = useState(null);
  const [pushStatus, setPushStatus] = useState('idle');
  const knownNoticeIdsRef = useRef(null);
  const pushSetupRef = useRef(false);

  useEffect(() => {
    if (!reminderBanner) return undefined;
    const timer = window.setTimeout(() => setReminderBanner(null), 12000);
    return () => window.clearTimeout(timer);
  }, [reminderBanner]);

  useEffect(() => {
    const unlock = () => unlockNotificationAudio();
    window.addEventListener('pointerdown', unlock, { once: true, capture: true });
    window.addEventListener('keydown', unlock, { once: true, capture: true });
    return () => {
      window.removeEventListener('pointerdown', unlock, { capture: true });
      window.removeEventListener('keydown', unlock, { capture: true });
    };
  }, []);

  function showInAppReminder(title, body) {
    setReminderBanner({ title, body, id: Date.now() });
    playNotificationSound();
  }

  useEffect(() => { loadNotices(); loadNoticeChanges(); loadBackendTasks(); }, []);
  useEffect(() => {
    try { localStorage.setItem('noticex_tasks', JSON.stringify(tasks)); }
    catch (error) { console.error('Could not save tasks:', error); }
  }, [tasks]);

  async function loadBackendTasks() {
    try {
      const response = await fetch(`${API_URL}/tasks`);
      if (!response.ok) return;
      const data = await response.json();
      if (Array.isArray(data) && data.length > 0) {
        setTasks((prevLocal) => {
          // Merge backend tasks with local tasks, preferring backend AI tasks
          const existingIds = new Set(prevLocal.map((t) => String(t.id)));
          const backendMapped = data.map((t) => ({
            id: String(t.id),
            title: t.task_name,
            subject: t.category || 'Academic',
            deadline: t.due_date ? String(t.due_date).slice(0, 10) : '',
            deadlineAt: t.due_date ? String(t.due_date).replace(' ', 'T') : '',
            priority: t.priority === 'Urgent' ? 'High' : t.priority === 'Important' ? 'Medium' : 'Low',
            description: t.required_documents?.length ? `Required: ${t.required_documents.join(', ')}` : '',
            status: t.status || 'Pending',
            sourceNoticeTitle: t.group_name || 'College Notice',
            createdAt: t.created_at || new Date().toISOString(),
          }));

          const merged = [...backendMapped];
          for (const local of prevLocal) {
            if (!backendMapped.some((b) => b.title.toLowerCase() === local.title.toLowerCase())) {
              merged.push(local);
            }
          }
          return merged;
        });
      }
    } catch {
      // Backend tasks optional if offline
    }
  }

  async function ensurePushSubscription() {
    if (pushSetupRef.current) return false;
    if (typeof window === 'undefined' || !('serviceWorker' in navigator) || !('PushManager' in window)) {
      setPushStatus('unsupported');
      return false;
    }
    if (!canUseDesktopNotifications()) {
      setPushStatus('permission-required');
      return false;
    }

    pushSetupRef.current = true;
    setPushStatus('checking');
    try {
      const registration = await Promise.race([
        navigator.serviceWorker.ready,
        new Promise((_, reject) => {
          window.setTimeout(() => reject(new Error('Service worker is not ready.')), 8000);
        }),
      ]);

      let subscription = await registration.pushManager.getSubscription();
      const keyResponse = await fetch(`${API_URL}/api/push/public-key`);
      if (!keyResponse.ok) throw new Error('Push public-key endpoint is unavailable.');
      const keyData = await keyResponse.json();
      const publicKey = keyData.publicKey || keyData.public_key;
      if (!publicKey) throw new Error('Push public key is missing.');

      const applicationServerKey = urlBase64ToUint8Array(publicKey);
      const currentKey = subscription?.options?.applicationServerKey
        ? new Uint8Array(subscription.options.applicationServerKey)
        : null;
      const keyMatches = !currentKey || (
        currentKey.length === applicationServerKey.length
        && currentKey.every((value, index) => value === applicationServerKey[index])
      );

      if (subscription && !keyMatches) {
        await subscription.unsubscribe();
        subscription = null;
      }

      if (!subscription) {
        subscription = await registration.pushManager.subscribe({
          userVisibleOnly: true,
          applicationServerKey,
        });
      }

      const saveResponse = await fetch(`${API_URL}/api/push/subscribe`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ subscription: subscription.toJSON() }),
      });
      if (!saveResponse.ok) throw new Error('Could not save the push subscription.');

      setPushStatus('subscribed');
      return true;
    } catch (error) {
      console.warn('[NoticeX] Background notifications are unavailable.', error);
      setPushStatus('error');
      return false;
    } finally {
      pushSetupRef.current = false;
    }
  }

  async function enableReminders() {
    if (typeof window === 'undefined' || !('Notification' in window)) {
      alert('Desktop notifications are not supported on this browser.');
      setReminderStatus('unsupported');
      return;
    }
    try {
      const permission = await Notification.requestPermission();
      setReminderStatus(permission);
      if (permission === 'granted') {
        setReminderError('');
        showInAppReminder(
          'NoticeX: Reminders enabled',
          'In-app reminders are active. Desktop toasts also require Windows notifications to be enabled.'
        );
        const shown = await showDesktopNotification(
          'NoticeX: Reminders enabled',
          'You will now receive notifications for approaching college deadlines while NoticeX is open.',
          'noticex-reminders-enabled'
        );
        if (!shown) {
          setReminderError('Permission was granted, but the desktop notification failed. In-app reminders will still appear while NoticeX is open.');
        }
        await ensurePushSubscription();
        checkTaskReminders(tasks);
      } else if (permission === 'denied') {
        alert('Notification permission was denied. Allow notifications for this site in your browser settings to enable reminders.');
      } else {
        alert('Notification permission was not granted. You can enable it later with the Enable reminders button.');
      }
    } catch (e) {
      console.error(e);
      setReminderStatus('denied');
      setReminderError('NoticeX could not request notification permission. Check your browser settings and try again.');
    }
  }

  async function testReminder() {
    const title = 'NoticeX test reminder';
    const body = 'This is how a deadline reminder will appear while NoticeX is open.';
    showInAppReminder(title, body);

    if (typeof window !== 'undefined' && 'Notification' in window && Notification.permission === 'granted') {
      const shown = await showDesktopNotification(title, body, `noticex-test-${Date.now()}`);
      setReminderError(
        shown
          ? 'In-app reminder shown. If you did not see a Windows toast, Windows notifications or Focus Assist are blocking it.'
          : 'In-app reminder shown. The desktop notification failed; check your browser and Windows notification settings.'
      );
    } else {
      setReminderError('In-app reminder shown. Desktop toast permission is not currently available; use Enable reminders and check Windows notification settings.');
    }
  }

  function checkTaskReminders(currentTasks) {
    const now = new Date();
    let delivered = 0;
    const canDesktopNotify = typeof window !== 'undefined' && 'Notification' in window && Notification.permission === 'granted';

    currentTasks.forEach((task) => {
      if (!task || !task.deadline || task.status === 'Completed') return;

      const deadline = getTaskDeadline(task);
      if (!deadline) return;
      const label = getReminderLabel(task, deadline, now);
      if (!label) return;

      const reminderStamp = task.deadlineAt || task.deadline;
      const reminderKey = `${REMINDER_PREFIX}${task.id}_${reminderStamp}`;
      if (readReminderFlag(reminderKey)) return;

      // Reserve the key before delivery so React StrictMode or a second tab
      // cannot send the same reminder twice.
      writeReminderFlag(reminderKey, JSON.stringify({ sentAt: new Date().toISOString(), label }));
      delivered += 1;

      const title = 'NoticeX deadline reminder';
      const body = `${task.title} ${label}. Open NoticeX to review your task.`;
      showInAppReminder(title, body);

      if (canDesktopNotify) {
        showDesktopNotification(title, body, reminderKey).then((shown) => {
          if (shown) return;
          setReminderError('The in-app reminder appeared, but the desktop notification failed. Check your browser and Windows notification settings.');
        });
      }
    });

    return delivered;
  }

  useEffect(() => {
    const check = () => checkTaskReminders(tasks);
    check();
    const intervalId = window.setInterval(check, 60 * 1000);
    return () => window.clearInterval(intervalId);
  }, [tasks]);

  useEffect(() => {
    const syncPermission = () => {
      if (!('Notification' in window)) {
        setReminderStatus('unsupported');
        return;
      }
      const permission = Notification.permission;
      setReminderStatus(permission);
      if (permission === 'granted' && document.visibilityState === 'visible') {
        ensurePushSubscription();
      }
    };

    syncPermission();
    window.addEventListener('focus', syncPermission);
    window.addEventListener('online', syncPermission);
    document.addEventListener('visibilitychange', syncPermission);
    return () => {
      window.removeEventListener('focus', syncPermission);
      window.removeEventListener('online', syncPermission);
      document.removeEventListener('visibilitychange', syncPermission);
    };
  }, []);

  useEffect(() => {
    if (reminderStatus === 'granted') {
      ensurePushSubscription();
    } else if (reminderStatus === 'denied') {
      setPushStatus('blocked');
    } else if (reminderStatus === 'unsupported') {
      setPushStatus('unsupported');
    } else {
      setPushStatus('permission-required');
    }
  }, [reminderStatus]);

  useEffect(() => {
    if (!('serviceWorker' in navigator)) return undefined;

    const handleMessage = (event) => {
      const message = event.data;
      if (message?.type !== 'noticex-push') return;
      const payload = message.payload || {};
      if (payload.noticeId && knownNoticeIdsRef.current) {
        knownNoticeIdsRef.current.add(String(payload.noticeId));
      }
      showInAppReminder(
        payload.title || 'New message in NoticeX',
        payload.body || 'A new notice or update was received.'
      );
      loadNotices();
      loadNoticeChanges();
      loadBackendTasks();
    };

    navigator.serviceWorker.addEventListener('message', handleMessage);
    return () => navigator.serviceWorker.removeEventListener('message', handleMessage);
  }, []);

  useEffect(() => {
    const refresh = () => {
      loadNotices();
      loadNoticeChanges();
      loadBackendTasks();
    };
    const intervalId = window.setInterval(refresh, 60 * 1000);
    const refreshWhenVisible = () => {
      if (!document.hidden) refresh();
    };

    document.addEventListener('visibilitychange', refreshWhenVisible);
    return () => {
      window.clearInterval(intervalId);
      document.removeEventListener('visibilitychange', refreshWhenVisible);
    };
  }, []);

  async function loadNoticeChanges() {
    try {
      const response = await fetch(`${API_URL}/api/notice-changes`);
      if (!response.ok) return;
      const data = await response.json();
      setNoticeChanges(Array.isArray(data) ? data : data.changes || []);
    } catch {
      // Change history is optional if an older backend is running.
    }
  }

  async function loadNotices() {
    try {
      const response = await fetch(`${API_URL}/api/notices`);
      if (!response.ok) throw new Error('Could not load notices');
      const data = await response.json();
      const nextNotices = Array.isArray(data) ? data : data.notices || [];
      const knownIds = knownNoticeIdsRef.current;

      if (knownIds === null) {
        // First load: remember existing notices without notifying for all of them.
        knownNoticeIdsRef.current = new Set(nextNotices.map((notice) => String(notice.id)));
      } else {
        const newNotices = nextNotices.filter((notice) => !knownIds.has(String(notice.id)));
        if (newNotices.length > 0) {
          newNotices.forEach((notice) => knownIds.add(String(notice.id)));
          const latest = newNotices[0];
          const title = newNotices.length === 1
            ? (latest.source_group ? `New message from ${latest.source_group}` : 'New NoticeX notice')
            : `${newNotices.length} new messages in NoticeX`;
          const body = newNotices.length === 1
            ? `${latest.title || 'A new notice'}${latest.sender_name ? ` • ${latest.sender_name}` : ''} was added to NoticeX.`
            : `The latest is "${latest.title || 'a new notice'}".`;

          showInAppReminder(title, body);
          if (canUseDesktopNotifications()) {
            showDesktopNotification(
              title,
              body,
              `noticex-notice-${latest.id}`
            ).catch(() => {});
          }
        }
      }

      setNotices(nextNotices);
      setBackendStatus('connected');
      setNoticeError('');
    } catch {
      setBackendStatus('offline');
      setNoticeError('Unable to connect to the backend. Make sure Flask is running on port 5000.');
    }
  }

  async function handlePdfUpload(event) {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (!file) return;
    if (!file.name.toLowerCase().endsWith('.pdf')) {
      setUploadMessage('Please select a PDF file.');
      return;
    }
    setIsUploading(true);
    setUploadMessage('Reading and processing PDF...');
    setSelectedFile(file);
    setPdfText('');
    setNoticeTitle('');
    setNoticeDeadline('');
    setUploadAnalysis(null);
    setShowReview(false);
    const formData = new FormData();
    formData.append('file', file);
    try {
      const response = await fetch(`${API_URL}/api/upload-pdf`, { method: 'POST', body: formData });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || data.message || 'PDF upload failed');
      setPdfText(data.extracted_text || '');
      setUploadAnalysis(data.analysis || null);
      const firstDeadline = (data.analysis?.deadlines || []).find((item) => item.date)?.date || '';
      setNoticeDeadline(firstDeadline);
      setNoticeTitle(file.name.replace(/\.pdf$/i, '').replace(/[_-]+/g, ' '));
      setSelectedCategory(CATEGORIES.includes(data.suggested_category) ? data.suggested_category : 'General');
      setUploadMessage(data.possible_duplicate && data.matched_notice?.title
        ? `PDF processed · ${data.page_count ?? '?'} page(s). Possible existing notice: ${data.matched_notice.title}. Saving may update that notice.`
        : `PDF processed successfully · ${data.page_count ?? '?'} page(s)`);
      setShowReview(true);
    } catch (error) {
      setUploadMessage(error.message || 'Could not process this PDF.');
    } finally { setIsUploading(false); }
  }

  async function handleSaveNotice() {
    if (!noticeTitle.trim() || !pdfText.trim()) {
      setUploadMessage('Please check the notice title and extracted content.');
      return;
    }
    setIsSaving(true);
    setUploadMessage('');
    try {
      const response = await fetch(`${API_URL}/api/notices`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ title: noticeTitle.trim(), description: pdfText.trim(), category: selectedCategory, deadline: noticeDeadline || null }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || data.message || 'Could not save notice');
      const savedNotice = data.notice || data;
      const savedTitle = noticeTitle.trim();
      const savedTitleKey = normalizeTitle(savedTitle);
      const newDeadline = noticeDeadline || (data.analysis?.deadlines || []).find((item) => item.date)?.date || '';
      const linkedTasksToUpdate = newDeadline ? tasks.filter((task) =>
        task.sourceNoticeTitle && normalizeTitle(task.sourceNoticeTitle) === savedTitleKey && task.deadline !== newDeadline
      ).length : 0;

      if (knownNoticeIdsRef.current) knownNoticeIdsRef.current.add(String(savedNotice.id));
      setNotices((old) => [savedNotice, ...old.filter((notice) => notice.id !== savedNotice.id)]);
      if (newDeadline && linkedTasksToUpdate > 0) {
        setTasks((old) => old.map((task) =>
          task.sourceNoticeTitle && normalizeTitle(task.sourceNoticeTitle) === savedTitleKey && task.deadline !== newDeadline
            ? { ...task, deadline: newDeadline, deadlineUpdatedAt: new Date().toISOString() }
            : task
        ));
      }
      setFilterCategory('All');
      setNoticeSearch('');
      setExpandedNoticeId(savedNotice.id ?? null);
      setShowReview(false);
      setSelectedFile(null);
      setPdfText('');
      setNoticeTitle('');
      setNoticeDeadline('');
      setSelectedCategory('General');
      setUploadAnalysis(null);
      const detectedChanges = Array.isArray(data.changes) ? data.changes : [];
      if (detectedChanges.length) {
        setNoticeChanges((old) => [...detectedChanges, ...old]);
      }
      const messages = [data.possible_duplicate ? 'Existing notice matched and updated.' : 'Notice saved successfully!'];
      if (detectedChanges.length) messages.push(`${detectedChanges.length} possible notice update(s) detected`);
      if (linkedTasksToUpdate) messages.push(`${linkedTasksToUpdate} linked task(s) updated to ${newDeadline}`);
      setUploadMessage(messages.join(' · '));
      await loadNoticeChanges();
      setPage(detectedChanges.length || linkedTasksToUpdate ? 'dashboard' : 'notices');
    } catch (error) {
      setUploadMessage(error.message || 'Could not save the notice.');
    } finally { setIsSaving(false); }
  }

  async function analyzeReviewedText() {
    if (!pdfText.trim()) {
      setUploadMessage('Please enter notice text before analyzing.');
      return;
    }

    setAnalysisBusy(true);
    setUploadMessage('Analyzing notice text...');

    try {
      const response = await fetch(`${API_URL}/api/analyze-notice`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: pdfText, title: noticeTitle.trim(), deadline: noticeDeadline || null }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || 'Notice analysis failed.');

      const analysis = data.analysis || null;
      setUploadAnalysis(analysis);
      const firstDeadline = (analysis?.deadlines || []).find((item) => item.date)?.date || '';
      if (firstDeadline) setNoticeDeadline(firstDeadline);
      if (analysis?.category && CATEGORIES.includes(analysis.category)) {
        setSelectedCategory(analysis.category);
      }
      setUploadMessage('Notice analysis complete. Review the results below.');
      setBackendStatus('connected');
    } catch (error) {
      setUploadMessage(error.message || 'Could not analyze this notice.');
    } finally {
      setAnalysisBusy(false);
    }
  }

  function createTaskFromAction(actionItem, analysis = uploadAnalysis) {
    const deadlines = analysis?.deadlines || [];
    const matchingDeadline = deadlines.find((item) =>
      item.original_text && actionItem.toLowerCase().includes(item.original_text.toLowerCase())
    );
    const deadline = matchingDeadline;
    const suggestedCategory = analysis?.category;

    setTaskTitle(actionItem.length > 100 ? `${actionItem.slice(0, 97)}...` : actionItem);
    setTaskDescription(actionItem);
    setTaskSourceNoticeTitle(noticeTitle.trim());
    setTaskSubject(CATEGORIES.includes(suggestedCategory) ? suggestedCategory : selectedCategory);
    setTaskDeadline(deadline?.date || noticeDeadline || '');
    setTaskPriority(analysis?.urgency === 'High' ? 'High' : analysis?.urgency === 'Medium' ? 'Medium' : 'Low');
    setTaskFilter('All');
    setPage('tasks');
  }

  function handleAddTask(event) {
    event.preventDefault();
    if (!taskTitle.trim()) return;
    const task = {
      id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
      title: taskTitle.trim(), subject: taskSubject, deadline: taskDeadline,
      priority: taskPriority, description: taskDescription.trim(), status: 'Pending',
      sourceNoticeTitle: taskSourceNoticeTitle.trim() || null,
      createdAt: new Date().toISOString(),
    };
    setTasks((old) => [task, ...old]);
    setTaskTitle(''); setTaskDeadline(''); setTaskDescription(''); setTaskPriority('Medium'); setTaskFilter('All'); setTaskSourceNoticeTitle('');
  }

  function toggleTaskStatus(id) {
    setTasks((old) => old.map((task) => task.id === id ? { ...task, status: task.status === 'Completed' ? 'Pending' : 'Completed' } : task));
  }
  function deleteTask(id) { setTasks((old) => old.filter((task) => task.id !== id)); }

  const today = new Date();
  const todayString = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}-${String(today.getDate()).padStart(2, '0')}`;
  const pendingTasks = tasks.filter((task) => task.status !== 'Completed');
  const completedTasks = tasks.filter((task) => task.status === 'Completed');
  const overdueTasks = pendingTasks.filter((task) => task.deadline && task.deadline < todayString);
  const visibleTasks = tasks.filter((task) => {
    if (taskFilter === 'Pending') return task.status !== 'Completed';
    if (taskFilter === 'Completed') return task.status === 'Completed';
    if (taskFilter === 'Overdue') return task.status !== 'Completed' && task.deadline && task.deadline < todayString;
    return true;
  });
  const visibleNotices = useMemo(() => notices.filter((notice) => {
    const title = notice.title || '';
    const description = notice.description || '';
    const query = noticeSearch.toLowerCase();
    return (title.toLowerCase().includes(query) || description.toLowerCase().includes(query)) &&
      (filterCategory === 'All' || (notice.category || 'General') === filterCategory);
  }), [notices, noticeSearch, filterCategory]);
  const importantNotices = useMemo(() => notices.map((notice, index) => ({ ...notice, _noticeXScore: getNoticePriority(notice), _noticeXKey: notice.id ?? `${notice.title}-${index}` }))
    .sort((a, b) => b._noticeXScore - a._noticeXScore).slice(0, 4), [notices]);

  function openUpload() {
    setPage('dashboard');
    window.setTimeout(() => fileInputRef.current?.click(), 0);
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <button className="brand" onClick={() => setPage('dashboard')} aria-label="NoticeX dashboard">
          <span className="brand-mark"><span className="bell">🔔</span><i /></span>
          <span className="brand-copy"><strong>Notice<span>X</span></strong><small>STUDENT NOTICE HUB</small></span>
        </button>
        <div className={`backend-pill ${backendStatus}`}><span className="status-dot" />
          {backendStatus === 'connected' ? 'Backend connected' : backendStatus === 'offline' ? 'Backend offline' : 'Connecting to backend'}
        </div>
        <p className="nav-label">WORKSPACE</p>
        <nav className="main-nav" aria-label="Main navigation">
          {NAV_ITEMS.map((item) => <button key={item.id} className={`nav-item ${page === item.id ? 'active' : ''}`} onClick={() => setPage(item.id)}>
            <span className="nav-icon">{item.icon}</span><span>{item.label}</span>
            {item.id === 'notices' && <span className="nav-count">{notices.length}</span>}
            {item.id === 'tasks' && <span className="nav-count">{pendingTasks.length}</span>}
          </button>)}
        </nav>
        <div className="sidebar-spacer" />
        <div className="sidebar-help"><div className="help-icon">✦</div><strong>Stay one step ahead.</strong><p>Your college updates, organized in one place.</p><button onClick={() => setPage('notices')}>Explore notices <span>→</span></button></div>
        <div className="sidebar-footer"><span className="footer-logo">N</span><span><strong>NoticeX</strong><small>Never miss what matters.</small></span><span className="footer-version">DEMO</span></div>
      </aside>

      <main className="main-area">
        <header className="topbar">
          <div className="breadcrumbs"><span>NoticeX</span><span className="crumb-slash">/</span><strong>{NAV_ITEMS.find((item) => item.id === page)?.label || 'Dashboard'}</strong></div>
          <div className="topbar-actions"><span className="today-label">{new Date().toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short' })}</span><button className="icon-action" title="Refresh notices" onClick={() => { loadNotices(); loadNoticeChanges(); loadBackendTasks(); }}>↻</button><div className="profile-avatar">S</div></div>
        </header>

        {reminderBanner && (
          <div className="reminder-toast" role="status" aria-live="polite">
            <span className="reminder-toast-icon" aria-hidden="true">🔔</span>
            <div className="reminder-toast-copy">
              <strong>{reminderBanner.title}</strong>
              <p>{reminderBanner.body}</p>
            </div>
            <button type="button" className="reminder-toast-close" onClick={() => setReminderBanner(null)} aria-label="Dismiss reminder">×</button>
          </div>
        )}

        <div className="page-content">
          {['permission-required', 'blocked', 'error'].includes(pushStatus) && (
            <div className={`push-alert ${pushStatus}`} role="status">
              <div className="push-alert-copy">
                <strong>{pushStatus === 'blocked' ? 'Background alerts are blocked' : pushStatus === 'error' ? 'Background alerts need attention' : 'Background alerts are off'}</strong>
                <span>
                  {pushStatus === 'blocked'
                    ? 'Allow notifications for NoticeX in Chrome site settings, then reload this page.'
                    : pushStatus === 'error'
                      ? 'NoticeX could not save the background subscription. Click below to retry.'
                      : 'Enable them once to get a notification with sound when the NoticeX tab is closed.'}
                </span>
              </div>
              <button type="button" onClick={enableReminders}>
                {pushStatus === 'blocked' ? 'Check browser permission' : 'Enable background notifications'}
              </button>
            </div>
          )}
          {page === 'dashboard' && <>
            <section className="welcome-hero">
              <div className="hero-content"><span className="eyebrow"><span className="eyebrow-dot" /> YOUR CAMPUS, IN THE LOOP</span>
                <h1>Never miss<br /><em>what matters.</em></h1>
                <p>All your college notices, deadlines, and important updates — organized in one simple place.</p>
                <div className="hero-actions"><button className="button-primary" onClick={() => setPage('notices')}>Explore notices <span>→</span></button><button className="button-ghost" onClick={openUpload}>＋ Upload a notice</button></div>
              </div>
              <div className="hero-art" aria-hidden="true"><div className="orbit orbit-one"/><div className="orbit orbit-two"/><div className="hero-bell">🔔<span className="bell-pulse"/></div><div className="floating-card float-top"><span className="mini-icon purple">▤</span><span><strong>New notice</strong><small>Just arrived</small></span><i /></div><div className="floating-card float-bottom"><span className="mini-icon orange">◷</span><span><strong>Deadline reminder</strong><small>Stay on track</small></span></div><div className="spark spark-one">✦</div><div className="spark spark-two">✧</div></div>
            </section>

            <section className="stats-grid" aria-label="Your overview">
              <article className="stat-card"><div className="stat-top"><span className="stat-icon purple-bg">▤</span><span className="stat-trend">LIVE</span></div><span className="stat-label">Total notices</span><strong>{notices.length}</strong><small>Available in your notice hub</small></article>
              <article className="stat-card"><div className="stat-top"><span className="stat-icon blue-bg">◷</span><span className="stat-soft">Keep an eye on</span></div><span className="stat-label">Pending tasks</span><strong>{pendingTasks.length}</strong><small>Tasks waiting for you</small></article>
              <article className="stat-card"><div className="stat-top"><span className="stat-icon orange-bg">!</span><span className="stat-soft">Needs attention</span></div><span className="stat-label">Overdue tasks</span><strong>{overdueTasks.length}</strong><small>Check your deadlines</small></article>
              <article className="stat-card"><div className="stat-top"><span className="stat-icon green-bg">✓</span><span className="stat-soft">Nice work</span></div><span className="stat-label">Completed tasks</span><strong>{completedTasks.length}</strong><small>Tasks you have finished</small></article>
            </section>

            {noticeChanges.length > 0 && <section className="panel recent-panel" style={{ marginBottom: '24px' }}>
              <div className="section-heading"><div><span className="section-kicker">NOTICE INTELLIGENCE</span><h2>Detected notice updates</h2><p>Possible deadline or instruction changes found in incoming notices.</p></div><span className="heading-icon">!</span></div>
              <div className="compact-notice-list">{noticeChanges.slice(0, 5).map((change, index) => <article className="compact-notice expanded" key={`${change.detected_at || 'change'}-${change.notice_id || index}-${index}`}>
                <div className="compact-notice-button"><span className="notice-type-icon">!</span><span className="compact-notice-info"><strong>{change.notice_title || 'Notice update detected'}</strong><small><span className="category-dot" />{change.change_type === 'deadline_changed' ? 'Deadline changed' : 'Instructions updated'}{change.detected_at ? ` · ${dateLabel(change.detected_at)}` : ''}</small></span></div>
                <div className="compact-notice-detail"><p>{change.message || 'A possible change was detected. Review the notice details.'}</p>
                  {(change.old_deadlines?.length > 0 || change.new_deadlines?.length > 0) && <p><strong>Previous deadline(s):</strong> {change.old_deadlines?.length ? change.old_deadlines.join(', ') : 'Not detected'}<br /><strong>New deadline(s):</strong> {change.new_deadlines?.length ? change.new_deadlines.join(', ') : 'Not detected'}</p>}
                </div>
              </article>)}</div>
            </section>}

            {importantNotices.length > 0 && <section className="panel recent-panel" style={{ marginBottom: '24px' }}>
              <div className="section-heading"><div><span className="section-kicker">SMART NOTICE RANKING</span><h2>Important for you</h2><p>NoticeX ranks notices using urgency words, category, and deadline proximity. Treat this as a helpful estimate, not an official decision.</p></div><span className="heading-icon">✦</span></div>
              <div className="compact-notice-list">{importantNotices.map((notice) => { const expanded = expandedNoticeId === notice._noticeXKey; return <article className={`compact-notice ${expanded ? 'expanded' : ''}`} key={notice._noticeXKey}>
                <button className="compact-notice-button" onClick={() => setExpandedNoticeId(expanded ? null : notice._noticeXKey)} aria-expanded={expanded}><span className="notice-type-icon">{notice._noticeXScore >= 75 ? '!' : '✦'}</span><span className="compact-notice-info"><strong>{notice.title || 'Untitled notice'}</strong><small><span className="category-dot" />{notice.category || 'General'} · {getPriorityLabel(notice._noticeXScore)} · Relevance score {notice._noticeXScore}/100{notice.deadline ? ` · Deadline: ${dateLabel(notice.deadline)}` : ''}</small></span><span className="chevron">{expanded ? '−' : '↗'}</span></button>
                {expanded && <div className="compact-notice-detail"><p>{notice.description || 'No content available.'}</p><p><strong>Why it was ranked:</strong> The score is estimated from notice wording, category, and deadline proximity.</p></div>}
              </article>; })}</div>
            </section>}

            <div className="dashboard-grid">
              <section className="panel upload-panel">
                <div className="section-heading"><div><span className="section-kicker">QUICK ACTION</span><h2>Upload a college notice</h2><p>Turn a PDF into a searchable, organized notice.</p></div><span className="heading-icon">↑</span></div>
                <button type="button" className="upload-dropzone" onClick={() => fileInputRef.current?.click()} disabled={isUploading}>
                  <span className="upload-symbol">↑</span><strong>{isUploading ? 'Processing your PDF…' : 'Choose a PDF to get started'}</strong><span>Browse files on your device</span><small>PDF files only</small>
                </button>
                <input ref={fileInputRef} className="hidden-file-input" type="file" accept=".pdf,application/pdf" onChange={handlePdfUpload} />
                {selectedFile && <div className="selected-file"><span className="file-badge">PDF</span><span className="selected-file-name">{selectedFile.name}</span><span className="file-size">{(selectedFile.size / 1024).toFixed(0)} KB</span></div>}
                {uploadMessage && <p className={`status-message ${uploadMessage.toLowerCase().includes('unable') || uploadMessage.toLowerCase().includes('failed') || uploadMessage.toLowerCase().includes('please') ? 'error-text' : ''}`} role="status">{uploadMessage}</p>}
                {showReview && <div className="review-card"><div className="review-heading"><div><h3>Review notice details</h3><p>Check these details before saving.</p></div><button type="button" className="text-button" onClick={() => setShowReview(false)}>Close</button></div>
                  <label className="field-label" htmlFor="notice-title">Notice title</label><input id="notice-title" className="form-input" value={noticeTitle} onChange={(event) => setNoticeTitle(event.target.value)} placeholder="Enter notice title" />
                  <label className="field-label" htmlFor="notice-category">Category</label><select id="notice-category" className="form-input" value={selectedCategory} onChange={(event) => setSelectedCategory(event.target.value)}>{CATEGORIES.map((category) => <option key={category}>{category}</option>)}</select>
                  <label className="field-label" htmlFor="notice-deadline">Deadline</label><input id="notice-deadline" type="date" className="form-input" value={noticeDeadline} onChange={(event) => setNoticeDeadline(event.target.value)} /><small className="analysis-footnote">{noticeDeadline ? 'Deadline auto-filled from the notice when detected. You can edit it.' : 'No deadline detected automatically. Select a date if this notice has a deadline.'}</small>
                  {uploadAnalysis && <section className="notice-intelligence-panel">
                    <div className="intelligence-heading"><div><span className="section-kicker">NOTICE INTELLIGENCE</span><h3>Analysis results</h3></div><span className={`priority-pill priority-${String(uploadAnalysis.urgency || 'Low').toLowerCase()}`}>{uploadAnalysis.urgency || 'Unknown'} urgency</span></div>
                    <p><strong>Suggested category:</strong> {uploadAnalysis.category || selectedCategory}</p>
                    <p><strong>Why this urgency?</strong> {uploadAnalysis.urgency_reason || 'No explanation available.'}</p>
                    <div className="intelligence-section"><h4>Detected deadlines</h4>
                      {uploadAnalysis.deadlines?.length ? uploadAnalysis.deadlines.map((item, index) => <article className="intelligence-item" key={`${item.date}-${index}`}><div><strong>{item.date ? dateLabel(item.date) : 'Date detected'}</strong><p>{item.context || item.original_text || 'Deadline detected in the notice.'}</p><small>{item.days_remaining < 0 ? `${Math.abs(item.days_remaining)} day(s) overdue` : item.days_remaining === 0 ? 'Due today' : item.days_remaining > 0 ? `${item.days_remaining} day(s) remaining` : 'Verify the date'}</small></div></article>) : <p>No explicit deadlines detected.</p>}
                    </div>
                    <div className="intelligence-section"><h4>Action items</h4>
                      {uploadAnalysis.action_items?.length ? uploadAnalysis.action_items.map((item, index) => <article className="intelligence-item" key={`${item}-${index}`}><p>{item}</p><button type="button" className="button-ghost" onClick={() => createTaskFromAction(item)}>＋ Create task</button></article>) : <p>No action items detected.</p>}
                    </div>
                    <small className="analysis-footnote">Method: {uploadAnalysis.analysis_method || 'Text analysis'}. Please verify extracted dates against the original notice.</small>
                  </section>}
                  <button type="button" className="button-ghost full-width analyze-button" onClick={analyzeReviewedText} disabled={analysisBusy || !pdfText.trim()}>{analysisBusy ? 'Analyzing notice…' : '✦ Re-analyze edited text'}</button>
                  <details className="extracted-details"><summary>Preview and edit extracted PDF text</summary><textarea className="form-input extracted-editable" value={pdfText} onChange={(event) => setPdfText(event.target.value)} rows={8} /></details>
                  <button type="button" className="button-primary full-width" onClick={handleSaveNotice} disabled={isSaving}>{isSaving ? 'Saving notice…' : 'Save notice'}</button>
                </div>}
              </section>

              <section className="panel recent-panel"><div className="section-heading"><div><span className="section-kicker">STAY UPDATED</span><h2>Latest notices</h2><p>The latest updates from your college.</p></div><button className="link-button" onClick={() => setPage('notices')}>View all <span>→</span></button></div>
                {noticeError && <p className="error-message">{noticeError}</p>}
                <div className="compact-notice-list">{notices.slice(0, 4).map((notice, index) => { const id = notice.id ?? `${notice.title}-${index}`; const expanded = expandedNoticeId === id; return <article className={`compact-notice ${expanded ? 'expanded' : ''}`} key={id}><button className="compact-notice-button" onClick={() => setExpandedNoticeId(expanded ? null : id)} aria-expanded={expanded}><span className="notice-type-icon">▤</span><span className="compact-notice-info"><strong>{notice.title || 'Untitled notice'}</strong><small><span className="category-dot" />{notice.category || 'General'} <span className="notice-date">· {dateLabel(notice.created_at || notice.createdAt || notice.date)}</span>{notice.deadline && <span className="notice-date"> · Deadline: {dateLabel(notice.deadline)}</span>}</small></span><span className="chevron">{expanded ? '−' : '↗'}</span></button>{expanded && <div className="compact-notice-detail">{notice.description || 'No content available.'}</div>}</article>; })}
                  {notices.length === 0 && <div className="empty-state small-empty"><span className="empty-icon">▤</span><strong>No notices yet</strong><p>Upload a PDF to add your first notice.</p><button className="link-button" onClick={openUpload}>Upload a notice →</button></div>}
                </div>
              </section>
            </div>
          </>}

          {page === 'notices' && <>
            <section className="page-intro"><div><span className="section-kicker">CAMPUS UPDATES</span><h1>Notice board</h1><p>Find important announcements, deadlines, and updates in one place.</p></div><button className="button-primary" onClick={openUpload}>＋ Upload PDF</button></section>
            <section className="panel all-notices-panel"><div className="notice-toolbar"><div className="search-field"><span>⌕</span><input value={noticeSearch} onChange={(event) => setNoticeSearch(event.target.value)} placeholder="Search notices by title or content…" /></div><span className="results-count">{visibleNotices.length} {visibleNotices.length === 1 ? 'notice' : 'notices'}</span></div>
              <div className="filter-row"><span>Filter by</span>{['All', ...CATEGORIES].map((category) => <button type="button" key={category} className={`filter-chip ${filterCategory === category ? 'active' : ''}`} onClick={() => setFilterCategory(category)}>{category}</button>)}</div>
              {noticeError && <p className="error-message">{noticeError}</p>}
              <div className="all-notice-list">{visibleNotices.map((notice, index) => { const id = notice.id ?? `${notice.title}-${index}`; const expanded = expandedNoticeId === id; return <article className={`notice-card ${expanded ? 'expanded' : ''}`} key={id}><button className="notice-card-button" onClick={() => setExpandedNoticeId(expanded ? null : id)} aria-expanded={expanded}><span className="notice-type-icon large">▤</span><span className="notice-card-main"><strong>{notice.title || 'Untitled notice'}</strong><span className="notice-card-meta"><span className="category-tag">{notice.category || 'General'}</span><span>{dateLabel(notice.created_at || notice.createdAt || notice.date)}</span>{notice.deadline && <span>Deadline: {dateLabel(notice.deadline)}</span>}</span></span><span className="open-label">{expanded ? 'Hide details' : 'View details'} <span>{expanded ? '−' : '↗'}</span></span></button>{expanded && <div className="notice-card-content"><p>{notice.description || 'No content available.'}</p></div>}</article>; })}
                {visibleNotices.length === 0 && <div className="empty-state"><span className="empty-icon">⌕</span><strong>No notices found</strong><p>Try another search or category, or upload a new PDF notice.</p><button className="button-primary" onClick={openUpload}>Upload a notice</button></div>}
              </div>
            </section>
          </>}

          {page === 'tasks' && <>
            <section className="page-intro"><div><span className="section-kicker">YOUR STUDENT PORTAL</span><h1>My tasks</h1><p>Keep track of assignments, deadlines, and college work.</p></div><button className="button-ghost" type="button" onClick={testReminder}>Test reminder</button><button className="button-primary" type="button" onClick={enableReminders}>{reminderStatus === 'granted' ? '✓ Reminders enabled' : reminderStatus === 'unsupported' ? 'Reminders unavailable' : '♧ Enable reminders'}</button></section>
            <p className="analysis-footnote">
            {reminderStatus === 'granted' ? 'In-app reminders are active while NoticeX is open. Windows toasts also require browser notifications to be allowed in Windows settings.' : reminderStatus === 'denied' ? 'Notifications are blocked in your browser. In-app reminders still appear here while NoticeX is open; allow notifications for Windows toasts.' : reminderStatus === 'unsupported' ? 'This browser does not support desktop notifications. In-app reminders still appear here while NoticeX is open.' : 'In-app reminders appear while NoticeX is open. Click Enable reminders to also request Windows toast notifications.'}
            {pushStatus === 'subscribed' ? ' Background notifications are active.' : pushStatus === 'checking' ? ' Setting up background notifications...' : pushStatus === 'permission-required' ? ' Enable reminders to activate background notifications.' : pushStatus === 'blocked' ? ' Background notifications are blocked by browser permission.' : pushStatus === 'unsupported' ? ' This browser does not support background notifications.' : pushStatus === 'error' ? ' Background notification setup failed; click Enable reminders to retry.' : ''}
            {reminderError ? ` ${reminderError}` : ''}
          </p>
            <section className="task-stats-grid"><article className="task-stat-card"><span>Total tasks</span><strong>{tasks.length}</strong></article><article className="task-stat-card"><span>Pending</span><strong>{pendingTasks.length}</strong></article><article className="task-stat-card warning"><span>Overdue</span><strong>{overdueTasks.length}</strong></article><article className="task-stat-card success"><span>Completed</span><strong>{completedTasks.length}</strong></article></section>
            <div className="tasks-layout"><section className="panel task-form-panel"><div className="section-heading"><div><span className="section-kicker">PLAN YOUR WORK</span><h2>Add a task</h2><p>Set a deadline and priority to stay organized.</p></div></div>
              <form onSubmit={handleAddTask}><label className="field-label" htmlFor="task-title">Task title</label><input id="task-title" className="form-input" value={taskTitle} onChange={(event) => setTaskTitle(event.target.value)} placeholder="e.g. Submit Python assignment" required />
                <label className="field-label" htmlFor="task-description">Description <span>(optional)</span></label><textarea id="task-description" className="form-input task-description" rows={3} value={taskDescription} onChange={(event) => setTaskDescription(event.target.value)} placeholder="Add a short note…" />
                {taskSourceNoticeTitle && <p className="analysis-footnote">Linked to notice: <strong>{taskSourceNoticeTitle}</strong>. Its deadline can update when this notice is revised.</p>}
                <div className="task-fields"><div><label className="field-label" htmlFor="task-subject">Category</label><select id="task-subject" className="form-input" value={taskSubject} onChange={(event) => setTaskSubject(event.target.value)}>{CATEGORIES.map((category) => <option key={category}>{category}</option>)}</select></div><div><label className="field-label" htmlFor="task-deadline">Deadline</label><input id="task-deadline" type="date" className="form-input" value={taskDeadline} onChange={(event) => setTaskDeadline(event.target.value)} /></div><div><label className="field-label" htmlFor="task-priority">Priority</label><select id="task-priority" className="form-input" value={taskPriority} onChange={(event) => setTaskPriority(event.target.value)}><option>Low</option><option>Medium</option><option>High</option></select></div></div>
                <button className="button-primary full-width" type="submit">＋ Add task</button>
              </form></section>
              <section className="panel task-list-panel"><div className="section-heading"><div><span className="section-kicker">YOUR CHECKLIST</span><h2>Task list</h2><p>Mark tasks complete when you finish.</p></div></div><div className="filter-row task-filter-row">{['All', 'Pending', 'Overdue', 'Completed'].map((filter) => <button type="button" key={filter} className={`filter-chip ${taskFilter === filter ? 'active' : ''}`} onClick={() => setTaskFilter(filter)}>{filter}</button>)}</div>
                <div className="task-list">{visibleTasks.map((task) => { const overdue = task.status !== 'Completed' && task.deadline && task.deadline < todayString; return <article className="task-row" key={task.id}><button type="button" className={`task-check ${task.status === 'Completed' ? 'checked' : ''}`} onClick={() => toggleTaskStatus(task.id)} aria-label={task.status === 'Completed' ? 'Mark pending' : 'Mark completed'}>{task.status === 'Completed' ? '✓' : ''}</button><div className="task-main"><strong className={task.status === 'Completed' ? 'task-done' : ''}>{task.title}</strong>{task.description && <p>{task.description}</p>}<div className="task-meta"><span>{task.subject}</span><span className={`priority-${(task.priority || 'Medium').toLowerCase()}`}>{task.priority || 'Medium'} priority</span>{task.deadline && <span className={overdue ? 'task-overdue' : ''}>{overdue ? 'Overdue · ' : 'Due · '}{task.deadline}</span>}{task.sourceNoticeTitle && <span>Linked notice</span>}<span>{task.status}</span></div></div><button type="button" className="delete-task" onClick={() => deleteTask(task.id)} aria-label={`Delete ${task.title}`}>×</button></article>; })}
                  {visibleTasks.length === 0 && <div className="empty-state small-empty"><span className="empty-icon">✓</span><strong>No tasks here</strong><p>Add a task or choose another filter.</p></div>}
                </div>
              </section></div>
          </>}
          <footer className="page-footer"><span>© {new Date().getFullYear()} NoticeX</span><span>Made for students, with clarity. <b>✦</b></span></footer>
        </div>
      </main>
    </div>
  );
}

export default App;
