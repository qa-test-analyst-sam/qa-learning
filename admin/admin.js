(() => {
  let overview = { accounts: [], enrollments: [], messages: [], counts: {} }
  const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, char => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char])
  const loginPanel = document.querySelector('#admin-login-panel')
  const loginForm = document.querySelector('#admin-login-form')
  const content = [...document.querySelectorAll('[data-admin-content]')]
  const message = document.querySelector('#admin-login-message')
  const pageNotice = document.querySelector('#admin-demo-notice')
  const pageTitles = { 'admin-overview': 'Admin dashboard', 'admin-courses': 'Courses', 'admin-students': 'Students', 'admin-enrollments': 'Enrollments', 'admin-assignments': 'Assignments', 'admin-certificates': 'Certificates', 'admin-reports': 'Course reports', 'admin-messages': 'Messages' }
  const pageDescriptions = { 'admin-overview': 'Platform activity at a glance.', 'admin-courses': 'Create courses and organize modules, lessons, materials, and quizzes.', 'admin-students': 'Review student accounts and their course registrations.', 'admin-enrollments': 'Enroll students and update their course progress.', 'admin-assignments': 'Create assignments and review student submissions.', 'admin-certificates': 'Issue and manage course completion certificates.', 'admin-reports': 'Review enrollment, progress, assignment, and quiz performance.', 'admin-messages': 'Read and manage messages sent through the public contact form.' }
  const activePage = () => {
    const requested = new URLSearchParams(location.search).get('page')
    const pageId = requested ? `admin-${requested}` : 'admin-overview'
    return pageTitles[pageId] ? pageId : 'admin-overview'
  }

  function showPage() {
    const pageId = activePage()
    content.forEach(section => { section.hidden = section.id !== pageId })
    if (pageNotice) pageNotice.hidden = pageId !== 'admin-overview'
    document.querySelector('#admin-page-title').textContent = pageTitles[pageId]
    document.querySelector('#admin-page-description').textContent = pageDescriptions[pageId]
    document.querySelectorAll('.admin-nav a').forEach(link => {
      const linkPage = new URL(link.href).searchParams.get('page') || 'overview'
      const selected = linkPage === pageId.replace('admin-', '')
      link.classList.toggle('active', selected)
      if (selected) link.setAttribute('aria-current', 'page')
      else link.removeAttribute('aria-current')
    })
  }

  async function request(path, options = {}) {
    const response = await fetch(path, { credentials: 'same-origin', ...options, headers: { 'Content-Type': 'application/json', ...(options.headers || {}) } })
    const payload = await response.json().catch(() => ({}))
    if (!response.ok) throw Object.assign(new Error(payload.error || `Request failed (${response.status})`), { status: response.status })
    return payload
  }

  function showLogin(show, text = '') {
    loginPanel.hidden = !show
    if (show) content.forEach(section => { section.hidden = true })
    else showPage()
    if (pageNotice) pageNotice.hidden = show || activePage() !== 'admin-overview'
    if (message) message.textContent = text
  }

  function renderAccounts() {
    const query = document.querySelector('#student-search').value.trim().toLowerCase()
    const tbody = document.querySelector('#students-table')
    const accounts = overview.accounts.filter(account => account.role === 'student').filter(account => {
      const courses = overview.enrollments.filter(item => item.account_id === account.id).map(item => item.course_title).join(' ')
      return `${account.name} ${account.email} ${courses}`.toLowerCase().includes(query)
    })
    tbody.innerHTML = accounts.length ? accounts.map(account => {
      const courses = overview.enrollments.filter(item => item.account_id === account.id)
      const joined = account.created_at ? new Date(account.created_at).toLocaleDateString() : '—'
      return `<tr><td><span class="admin-student-name">${escapeHtml(account.name)}</span>${account.role === 'admin' ? '<span class="admin-subline">Administrator</span>' : ''}</td><td>${escapeHtml(account.email)}</td><td>${courses.length ? `<div class="admin-course-pills">${courses.map(item => `<span class="admin-course-pill">${escapeHtml(item.course_title)}</span>`).join('')}</div>` : '<span class="admin-subline">No enrollments yet</span>'}</td><td>${escapeHtml(joined)}</td></tr>`
    }).join('') : `<tr><td colspan="4" class="admin-empty">${overview.accounts.some(account => account.role === 'student') ? 'No matching student accounts.' : 'No student accounts are stored in this server database yet. Older browser-only accounts are not available here.'}</td></tr>`
  }

  function renderEnrollments() {
    const query = document.querySelector('#enrollment-search').value.trim().toLowerCase()
    const tbody = document.querySelector('#enrollments-table')
    const enrollments = overview.enrollments.filter(item => `${item.student_name} ${item.student_email} ${item.course_title}`.toLowerCase().includes(query))
    tbody.innerHTML = enrollments.length ? enrollments.map(item => {
      const percent = Math.max(0, Math.min(100, Number(item.progress) || 0))
      return `<tr><td><span class="admin-student-name">${escapeHtml(item.student_name)}</span><span class="admin-subline">${escapeHtml(item.student_email)}</span></td><td>${escapeHtml(item.course_title)}</td><td><form class="progress-edit" data-enrollment-progress="${item.id}"><input type="number" name="progress" min="0" max="100" value="${percent}" aria-label="Progress percent" /><span>%</span><button type="submit">Save</button></form></td><td>${escapeHtml(item.enrolled_at ? new Date(item.enrolled_at).toLocaleDateString() : "�")}</td><td><button type="button" class="text-action danger" data-enrollment-delete="${item.id}">Remove</button></td></tr>`
    }).join('') : '<tr><td colspan="5" class="admin-empty">No matching enrollments yet.</td></tr>'
  }

  function renderMessages() {
    const filter = document.querySelector('#message-filter').value
    const list = document.querySelector('#messages-list')
    const messages = overview.messages.filter(item => filter === 'all' || !item.is_read)
    document.querySelector('#admin-message-count').textContent = overview.messages.length
    document.querySelector('#admin-unread-count').textContent = `${overview.messages.filter(item => !item.is_read).length} unread`
    list.innerHTML = messages.length ? messages.map(item => `<article class="admin-message ${item.is_read ? '' : 'unread'}"><div><div class="admin-message-head"><strong>${escapeHtml(item.name)}</strong><a href="mailto:${escapeHtml(item.email)}">${escapeHtml(item.email)}</a><time>${escapeHtml(item.received_at ? new Date(item.received_at).toLocaleString() : '')}</time>${item.is_read ? '' : '<span class="message-state">UNREAD</span>'}</div><p>${escapeHtml(item.message)}</p></div><button type="button" data-message-id="${item.id}" data-read-state="${item.is_read ? 'true' : 'false'}">${item.is_read ? 'Mark unread' : 'Mark read'}</button></article>`).join('') : '<div class="admin-empty">No contact messages yet.</div>'
    list.querySelectorAll('[data-message-id]').forEach(button => button.addEventListener('click', async () => {
      try {
        const isRead = button.dataset.readState !== 'true'
        await request(`/api/admin/messages/${button.dataset.messageId}`, { method: 'PUT', body: JSON.stringify({ read: isRead }) })
        await loadOverview()
      } catch (error) { if (message) message.textContent = error.message }
    }))
  }

  function render() {
    document.querySelector('#admin-account-count').textContent = overview.accounts.filter(item => item.role === 'student').length
    document.querySelector('#admin-enrollment-count').textContent = overview.enrollments.length
    const counts = overview.counts || {}
    document.querySelector('#admin-course-count').textContent = counts.courses || 0
    document.querySelector('#admin-course-detail').textContent = `${counts.published_courses || 0} published`
    document.querySelector('#admin-assignment-count').textContent = counts.assignments || 0
    document.querySelector('#admin-submission-count').textContent = counts.pending_submissions || 0
    document.querySelector('#admin-certificate-count').textContent = counts.certificates || 0
    renderAccounts()
    renderEnrollments()
    renderMessages()
  }

  async function loadOverview() {
    const result = await request('/api/admin/overview')
    overview = result
    showLogin(false)
    render()
    document.dispatchEvent(new CustomEvent('testatlas:admin-ready'))
  }

  loginForm.addEventListener('submit', async event => {
    event.preventDefault()
    const button = loginForm.querySelector('button[type="submit"]')
    button.disabled = true
    const formData = new FormData(loginForm)
    try {
      await request('/api/admin/sessions', { method: 'POST', body: JSON.stringify({ email: formData.get('email'), password: formData.get('password') }) })
      loginForm.reset()
      await loadOverview()
    } catch (error) {
      if (message) message.textContent = error.message
    } finally { button.disabled = false }
  })

  document.addEventListener('testatlas:overview-updated', event => { overview = event.detail; render() })
  document.querySelector('#student-search').addEventListener('input', renderAccounts)
  document.querySelector('#enrollment-search').addEventListener('input', renderEnrollments)
  document.querySelector('#message-filter').addEventListener('change', renderMessages)
  loadOverview().catch(error => {
    if (error.status === 401) showLogin(true)
    else showLogin(true, 'Database API is unavailable. Start the TestAtlas server or deploy the site with its API.')
  })
})()
