(() => {
  const keys = {
    accounts: 'testatlas-demo-accounts',
    activeAccount: 'testatlas-demo-account',
    enrollments: 'testatlas-admin-enrollments',
    progress: 'testatlas-learning-progress',
    messages: 'testatlas-contact-messages'
  }
  const read = key => {
    try { return JSON.parse(localStorage.getItem(key)) || [] } catch { return [] }
  }
  const write = (key, value) => {
    try { localStorage.setItem(key, JSON.stringify(value)) } catch {}
  }
  const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, char => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char])
  let accounts = read(keys.accounts)
  let activeAccount = null
  try { activeAccount = JSON.parse(localStorage.getItem(keys.activeAccount) || 'null') } catch {}
  if (activeAccount?.email && !accounts.some(item => item.email?.toLowerCase() === activeAccount.email.toLowerCase())) {
    accounts.push(activeAccount)
    write(keys.accounts, accounts)
  }

  let enrollments = read(keys.enrollments)
  let progress = {}
  try { progress = JSON.parse(localStorage.getItem(keys.progress) || '{}') } catch {}
  const progressCourses = progress.courses || []
  progressCourses.forEach(course => {
    const email = activeAccount?.email || 'guest@local.test'
    const existing = enrollments.find(item => item.courseId === course.id && item.studentEmail === email)
    if (existing) existing.progress = course.progress || 0
    else enrollments.push({ courseId: course.id, courseTitle: course.title, studentName: activeAccount?.name || 'Guest student', studentEmail: email, enrolledAt: course.enrolledAt || new Date().toISOString(), progress: course.progress || 0 })
  })
  write(keys.enrollments, enrollments)
  let messages = read(keys.messages)

  document.querySelector('#admin-account-count').textContent = accounts.length
  document.querySelector('#admin-enrollment-count').textContent = enrollments.length
  document.querySelector('#admin-message-count').textContent = messages.length
  document.querySelector('#admin-unread-count').textContent = `${messages.filter(item => !item.read).length} unread`

  function renderAccounts() {
    const query = document.querySelector('#student-search').value.trim().toLowerCase()
    const tbody = document.querySelector('#students-table')
    const filtered = accounts.filter(account => {
      const courses = enrollments.filter(item => item.studentEmail?.toLowerCase() === account.email?.toLowerCase()).map(item => item.courseTitle).join(' ')
      return `${account.name || ''} ${account.email || ''} ${courses}`.toLowerCase().includes(query)
    })
    tbody.innerHTML = filtered.length ? filtered.map(account => {
      const courses = enrollments.filter(item => item.studentEmail?.toLowerCase() === account.email?.toLowerCase())
      const joined = account.createdAt ? new Date(account.createdAt).toLocaleDateString() : '—'
      return `<tr><td><span class="admin-student-name">${escapeHtml(account.name || 'Student')}</span></td><td>${escapeHtml(account.email)}</td><td>${courses.length ? `<div class="admin-course-pills">${courses.map(item => `<span class="admin-course-pill">${escapeHtml(item.courseTitle)}</span>`).join('')}</div>` : '<span class="admin-subline">No enrollments yet</span>'}</td><td>${escapeHtml(joined)}</td></tr>`
    }).join('') : '<tr><td colspan="4" class="admin-empty">No matching student accounts.</td></tr>'
  }

  function renderEnrollments() {
    const query = document.querySelector('#enrollment-search').value.trim().toLowerCase()
    const tbody = document.querySelector('#enrollments-table')
    const filtered = enrollments.filter(item => `${item.studentName || ''} ${item.studentEmail || ''} ${item.courseTitle || ''}`.toLowerCase().includes(query))
    tbody.innerHTML = filtered.length ? filtered.map(item => {
      const percent = Math.max(0, Math.min(100, Number(item.progress) || 0))
      return `<tr><td><span class="admin-student-name">${escapeHtml(item.studentName || 'Student')}</span><span class="admin-subline">${escapeHtml(item.studentEmail)}</span></td><td>${escapeHtml(item.courseTitle)}</td><td><div class="admin-progress"><div class="admin-progress-track"><span style="width:${percent}%"></span></div><strong>${percent}%</strong></div></td><td>${escapeHtml(item.enrolledAt ? new Date(item.enrolledAt).toLocaleDateString() : '—')}</td></tr>`
    }).join('') : '<tr><td colspan="4" class="admin-empty">No matching enrollments yet.</td></tr>'
  }

  function renderMessages() {
    const filter = document.querySelector('#message-filter').value
    const list = document.querySelector('#messages-list')
    const filtered = messages.filter(message => filter === 'all' || !message.read)
    list.innerHTML = filtered.length ? filtered.map((message, index) => {
      const key = `${message.receivedAt || ''}|${message.email || ''}`
      return `<article class="admin-message ${message.read ? '' : 'unread'}"><div><div class="admin-message-head"><strong>${escapeHtml(message.name || 'Website visitor')}</strong><a href="mailto:${escapeHtml(message.email)}">${escapeHtml(message.email)}</a><time>${escapeHtml(message.receivedAt ? new Date(message.receivedAt).toLocaleString() : '')}</time>${message.read ? '' : '<span class="message-state">UNREAD</span>'}</div><p>${escapeHtml(message.message)}</p></div><button type="button" data-message-key="${escapeHtml(key)}">${message.read ? 'Mark unread' : 'Mark read'}</button></article>`
    }).join('') : '<div class="admin-empty">No contact messages yet.</div>'
    list.querySelectorAll('[data-message-key]').forEach(button => button.addEventListener('click', () => {
      const key = button.dataset.messageKey
      const message = messages.find(item => `${item.receivedAt || ''}|${item.email || ''}` === key)
      if (message) message.read = !message.read
      write(keys.messages, messages)
      document.querySelector('#admin-unread-count').textContent = `${messages.filter(item => !item.read).length} unread`
      renderMessages()
    }))
  }

  document.querySelector('#student-search').addEventListener('input', renderAccounts)
  document.querySelector('#enrollment-search').addEventListener('input', renderEnrollments)
  document.querySelector('#message-filter').addEventListener('change', renderMessages)
  renderAccounts()
  renderEnrollments()
  renderMessages()
})()
