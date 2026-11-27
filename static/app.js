const roomList = document.querySelector('#room-list');
const messageList = document.querySelector('#message-list');
const memberList = document.querySelector('#member-list');
const memberCount = document.querySelector('#member-count');
const roomTitle = document.querySelector('#room-title');
const roomDescription = document.querySelector('#room-description');
const connectionPill = document.querySelector('#connection-pill');
const connectionLabel = document.querySelector('#connection-label');
const messageForm = document.querySelector('#message-form');
const messageInput = document.querySelector('#message-input');
const sendButton = document.querySelector('#send-button');
const charCount = document.querySelector('#char-count');
const joinDialog = document.querySelector('#join-dialog');
const joinForm = document.querySelector('#join-form');
const nicknameInput = document.querySelector('#nickname-input');
const joinError = document.querySelector('#join-error');
const skipJoin = document.querySelector('#skip-join');

let rooms = [];
let activeRoom = null;
let activeSocket = null;
let nickname = '';

function setConnection(state, label) {
  connectionPill.classList.toggle('connected', state === 'connected');
  connectionPill.classList.toggle('disconnected', state === 'disconnected');
  connectionLabel.textContent = label;
}

function setComposerEnabled(enabled) {
  messageInput.disabled = !enabled;
  sendButton.disabled = !enabled;
  messageInput.placeholder = enabled ? '输入消息…' : '加入聊天室后输入消息…';
}

function formatTime(value) {
  const date = new Date(value);
  return new Intl.DateTimeFormat('zh-CN', { hour: '2-digit', minute: '2-digit', hour12: false }).format(date);
}

function clearMessages() {
  messageList.replaceChildren();
}

function showEmptyState() {
  clearMessages();
  const wrapper = document.createElement('div');
  wrapper.className = 'empty-state';
  wrapper.id = 'empty-state';
  wrapper.innerHTML = '<div class="empty-icon" aria-hidden="true">聊</div><strong>开始一段交流</strong><span>输入昵称并加入聊天室，消息会实时送达房间内的成员。</span>';
  messageList.append(wrapper);
}

function appendSystemNotice(text) {
  const notice = document.createElement('div');
  notice.className = 'system-notice';
  notice.textContent = text;
  messageList.append(notice);
  messageList.scrollTop = messageList.scrollHeight;
}

function appendMessage(item) {
  document.querySelector('#empty-state')?.remove();
  const row = document.createElement('article');
  row.className = `message-row${item.nickname === nickname ? ' mine' : ''}`;
  const avatar = document.createElement('div');
  avatar.className = 'message-avatar';
  avatar.textContent = Array.from(item.nickname)[0] || '?';
  const body = document.createElement('div');
  body.className = 'message-body';
  const meta = document.createElement('div');
  meta.className = 'message-meta';
  const author = document.createElement('span');
  author.className = 'message-author';
  author.textContent = item.nickname;
  const time = document.createElement('time');
  time.dateTime = item.created_at;
  time.textContent = formatTime(item.created_at);
  meta.append(author, time);
  const content = document.createElement('div');
  content.className = 'message-content';
  content.textContent = item.content;
  body.append(meta, content);
  row.append(avatar, body);
  messageList.append(row);
  messageList.scrollTop = messageList.scrollHeight;
}

function renderMembers(names) {
  memberCount.textContent = String(names.length);
  memberList.replaceChildren();
  if (names.length === 0) {
    const empty = document.createElement('li');
    empty.className = 'empty-members';
    empty.textContent = '当前没有在线成员';
    memberList.append(empty);
    return;
  }
  names.forEach((name) => {
    const row = document.createElement('li');
    row.className = 'member-row';
    const avatar = document.createElement('span');
    avatar.className = 'member-avatar';
    avatar.textContent = Array.from(name)[0] || '?';
    const label = document.createElement('span');
    label.textContent = name;
    row.append(avatar, label);
    if (name === nickname) {
      const you = document.createElement('span');
      you.className = 'member-you';
      you.textContent = '我';
      row.append(you);
    }
    memberList.append(row);
  });
}

function renderRooms() {
  roomList.replaceChildren();
  rooms.forEach((room, index) => {
    const button = document.createElement('button');
    button.className = `room-button${room.id === activeRoom?.id ? ' active' : ''}`;
    button.type = 'button';
    button.innerHTML = `<span class="room-name"><span class="room-glyph">${['◉', '▤', '⌘', '☼'][index % 4]}</span></span>`;
    button.querySelector('.room-name').append(document.createTextNode(room.name));
    roomList.append(button);
  });
}

function selectRoom(room) {
  activeRoom = room;
  roomTitle.textContent = room.name;
  roomDescription.textContent = room.description;
  renderRooms();
  if (activeSocket) {
    activeSocket.close();
    activeSocket = null;
  }
  renderMembers([]);
  setComposerEnabled(false);
  if (nickname) connectToRoom(room);
  else {
    setConnection('disconnected', '尚未连接');
    showEmptyState();
  }
}

function connectToRoom(room) {
  setConnection('connecting', '正在连接');
  showEmptyState();
  const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
  const params = new URLSearchParams({ nickname });
  const socket = new WebSocket(`${protocol}//${location.host}/ws/${encodeURIComponent(room.id)}?${params}`);
  activeSocket = socket;
  socket.addEventListener('open', () => {
    if (activeSocket !== socket) return;
    setConnection('connected', '已连接');
    setComposerEnabled(true);
    messageInput.focus();
  });
  socket.addEventListener('message', (event) => {
    if (activeSocket !== socket) return;
    const payload = JSON.parse(event.data);
    if (payload.type === 'history') {
      clearMessages();
      if (payload.items.length === 0) showEmptyState();
      payload.items.forEach(appendMessage);
    } else if (payload.type === 'message') {
      appendMessage(payload.item);
    } else if (payload.type === 'presence') {
      renderMembers(payload.members);
      if (payload.notice) appendSystemNotice(payload.notice);
    } else if (payload.type === 'error') {
      appendSystemNotice(payload.message);
    }
  });
  socket.addEventListener('close', () => {
    if (activeSocket !== socket) return;
    setConnection('disconnected', '连接已断开');
    setComposerEnabled(false);
  });
  socket.addEventListener('error', () => {
    if (activeSocket !== socket) return;
    setConnection('disconnected', '连接失败');
    setComposerEnabled(false);
  });
}

roomList.addEventListener('click', (event) => {
  const button = event.target.closest('.room-button');
  if (!button) return;
  const index = [...roomList.children].indexOf(button);
  if (rooms[index]) selectRoom(rooms[index]);
});

joinForm.addEventListener('submit', (event) => {
  event.preventDefault();
  const value = nicknameInput.value.trim().replace(/\s+/g, ' ').slice(0, 20);
  if (!value) {
    joinError.textContent = '请输入 1 至 20 个字符的昵称。';
    return;
  }
  nickname = value;
  localStorage.setItem('lan-chat-nickname', nickname);
  joinDialog.close();
  joinError.textContent = '';
  connectToRoom(activeRoom || rooms[0]);
});

skipJoin.addEventListener('click', () => joinDialog.close());

messageForm.addEventListener('submit', (event) => {
  event.preventDefault();
  const content = messageInput.value.trim();
  if (!content || !activeSocket || activeSocket.readyState !== WebSocket.OPEN) return;
  activeSocket.send(JSON.stringify({ content }));
  messageInput.value = '';
  charCount.textContent = '0 / 500';
  messageInput.style.height = 'auto';
  messageInput.focus();
});

messageInput.addEventListener('input', () => {
  charCount.textContent = `${Array.from(messageInput.value).length} / 500`;
  messageInput.style.height = 'auto';
  messageInput.style.height = `${Math.min(messageInput.scrollHeight, 130)}px`;
});

messageInput.addEventListener('keydown', (event) => {
  if (event.key === 'Enter' && !event.shiftKey) {
    event.preventDefault();
    messageForm.requestSubmit();
  }
});

async function start() {
  try {
    const response = await fetch('/api/rooms');
    if (!response.ok) throw new Error('无法读取聊天室列表');
    rooms = await response.json();
    activeRoom = rooms[0];
    roomTitle.textContent = activeRoom.name;
    roomDescription.textContent = activeRoom.description;
    renderRooms();
    const savedName = localStorage.getItem('lan-chat-nickname');
    if (savedName) nicknameInput.value = savedName;
    joinDialog.showModal();
  } catch (error) {
    setConnection('disconnected', '服务暂不可用');
    showEmptyState();
  }
}

start();
