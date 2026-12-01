(() => {
  const auth = document.querySelector('#dashboard-auth')
  const authForm = document.querySelector('#dashboard-auth-form')
  const authMessage = document.querySelector('#dashboard-auth-message')
  const content = document.querySelector('#student-content')
  let authMode = 'login'
  let dashboard = { courses: [], activity: [], recentVideos: [], assignments: [], certificates: [] }

  const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, char => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char])
  async function request(path, options = {}) {
    const response = await fetch(path, { credentials: 'same-origin', ...options, headers: { 'Content-Type': 'application/json', ...(options.headers || {}) } })
    const result = await response.json().catch(() => ({}))
    if (!response.ok) throw new Error(result.error || `Request failed (${response.status})`)
    return result
  }

  function showAuthError(text) { authMessage.textContent = text }
  function setAuthMode(mode) {
    authMode = mode
    const signup = mode === 'signup'
    document.querySelector('#dashboard-name-field').hidden = !signup
    document.querySelector('#dashboard-name').required = signup
    document.querySelector('#dashboard-password').minLength = signup ? 8 : 1
    document.querySelector('#dashboard-auth-title').textContent = signup ? 'Create your TestAtlas account' : 'Sign in to your learning dashboard'
    document.querySelector('#dashboard-auth-copy').textContent = signup ? 'Your account and course progress will be saved in the TestAtlas database.' : 'Use your TestAtlas account to view your saved courses and progress.'
    document.querySelector('#dashboard-auth-submit').innerHTML = signup ? 'Create account <span>→</span>' : 'Sign in <span>→</span>'
    document.querySelector('#dashboard-auth-switch').textContent = signup ? 'Already have an account? Sign in' : 'New to TestAtlas? Create an account'
    authMessage.textContent = ''
  }

  async function loadDashboard() {
    const result = await request('/api/dashboard')
    dashboard = result
    try { localStorage.setItem('testatlas-server-session', 'active') } catch {}
    document.querySelector('#student-name').textContent = result.account?.name ? `, ${result.account.name.trim().split(/\s+/)[0]}` : ''
    auth.hidden = true
    content.hidden = false
    render()
  }

  function renderCourses() {
    const list = document.querySelector('#enrolled-courses')
    const active = dashboard.courses.filter(course => course.progress < 100)
    const complete = dashboard.courses.filter(course => course.progress >= 100)
    document.querySelector('#stat-in-progress').textContent = active.length
    document.querySelector('#stat-completed').textContent = complete.length
    document.querySelector('#stat-certificates').textContent = complete.length
    document.querySelector('#stat-time').textContent = `${Math.round(dashboard.activity.length * 8)}m`
    if (!dashboard.courses.length) {
      list.innerHTML = '<div class="dashboard-empty"><span>＋</span><strong>Your learning journey starts here</strong><p>Enroll in a course to see progress and lessons here.</p><a class="button button-small" href="courses.html#course-catalog">Explore courses <span>→</span></a></div>'
      return
    }
    list.innerHTML = dashboard.courses.map(course => {
      const progress = Math.max(0, Math.min(100, Number(course.progress) || 0))
      const nextLesson = Math.min(5, Math.floor(progress / 20) + 1)
      const href = course.href || `course-${encodeURIComponent(course.id)}.html`
      return `<article class="enrolled-course"><div class="course-card-mark">${escapeHtml((course.title || 'Q').slice(0, 1))}</div><div class="enrolled-course-main"><div class="enrolled-course-title"><div><span class="course-status">${progress >= 100 ? 'COMPLETED' : 'IN PROGRESS'}</span><h3>${escapeHtml(course.title)}</h3></div><strong>${progress}%</strong></div><div class="progress-track"><span style="width:${progress}%"></span></div><div class="course-card-actions">${progress >= 100 ? `<a class="text-button" href="${href}">Review course →</a>` : `<a class="button button-small" href="${href}#course-videos">Continue learning <span>→</span></a><button class="lesson-complete-button" type="button" data-complete-course="${escapeHtml(course.id)}">Mark lesson ${nextLesson} complete</button>`}</div></div></article>`
    }).join('')
    list.querySelectorAll('[data-complete-course]').forEach(button => button.addEventListener('click', async () => {
      const course = dashboard.courses.find(item => item.id === button.dataset.completeCourse)
      if (!course) return
      button.disabled = true
      try {
        course.progress = Math.min(100, course.progress + 20)
        await request('/api/enrollments/progress', { method: 'PUT', body: JSON.stringify({ courseId: course.id, progress: course.progress }) })
        dashboard.activity.unshift({ type: 'lesson', detail: `${course.title}: ${course.progress}%`, date: new Date().toISOString() })
        render()
      } catch (error) { button.disabled = false; showAuthError(error.message) }
    }))
  }

  function renderRecent() {
    const list = document.querySelector('#recent-videos')
    if (!dashboard.recentVideos.length) {
      list.innerHTML = '<p class="empty-inline">Videos you open from a course will appear here.</p>'
      return
    }
    list.innerHTML = dashboard.recentVideos.map(video => {
      const courseHref = /^course-[a-z0-9-]+\.html$/i.test(video.href || '') ? video.href : 'courses.html#course-catalog'
      const href = courseHref.includes('#') ? courseHref : `${courseHref}#course-videos`
      return `<a class="recent-video" href="${escapeHtml(href)}"><span class="recent-play">▶</span><span><strong>${escapeHtml(video.title)}</strong><small>${escapeHtml(video.course)} · ${new Date(video.watchedAt).toLocaleDateString()}</small></span><span class="recent-arrow">↗</span></a>`
    }).join('')
  }

  function renderTasks() {
    const tasks = dashboard.courses.filter(course => course.progress < 100).slice(0, 4)
    const container = document.querySelector('#upcoming-work')
    container.innerHTML = tasks.length ? tasks.map((course, index) => `<article class="work-item"><span class="work-icon ${index % 2 ? 'assignment' : 'assessment'}">${index % 2 ? '↗' : '✓'}</span><div><small>${index % 2 ? 'PRACTICE ACTIVITY' : 'ASSESSMENT'} · ${escapeHtml(course.title)}</small><strong>${index % 2 ? 'Complete the next course activity' : 'Review the next lesson and quiz'}</strong><span>Suggested next step</span></div></article>`).join('') : '<p class="empty-inline">Enroll in a course to see suggested assessments and practice activities.</p>'
  }

  function renderCertificates() {
    const list = document.querySelector('#certificates-list')
    document.querySelector('#stat-certificates').textContent = (dashboard.certificates || []).length
    list.innerHTML = dashboard.certificates?.length ? dashboard.certificates.map(item => `<article class="certificate-item"><span>CERT</span><div><strong><a href="certificate.html?certificate=${encodeURIComponent(item.certificate_no)}">${escapeHtml(item.course_title)}</a></strong><small>${escapeHtml(item.certificate_no)} - ${escapeHtml(item.issued_at ? new Date(item.issued_at).toLocaleDateString() : '')}</small></div><span class="certificate-earned">ISSUED</span></article>`).join('') : '<div class="certificate-empty"><span>CERT</span><p>Complete a course to earn a certificate.</p></div>'
  }

  function renderAssignments() {
    const assignments = dashboard.assignments || []
    const container = document.querySelector('#student-assignments')
    if (!container) return
    container.innerHTML = assignments.length ? assignments.map(item => `<article class="student-assignment"><div><strong>${escapeHtml(item.title)}</strong><small>${escapeHtml(item.course_title)}${item.due_date ? ` � Due ${escapeHtml(item.due_date)}` : ''}</small><p>${escapeHtml(item.instructions)}</p>${item.status === 'reviewed' ? `<p class="assignment-feedback">Grade: ${escapeHtml(item.grade)} � ${escapeHtml(item.feedback)}</p>` : ''}</div>${item.status === 'reviewed' ? '<span class="course-status">REVIEWED</span>' : `<form data-assignment-submit="${item.id}"><textarea name="response" rows="3" required maxlength="20000" placeholder="Write your assignment response">${escapeHtml(item.response || '')}</textarea><button class="button button-small" type="submit">${item.status === 'submitted' ? 'Update submission' : 'Submit assignment'}</button></form>`}</article>`).join('') : '<p class="empty-inline">There are no assignments for your enrolled courses right now.</p>'
    container.querySelectorAll('[data-assignment-submit]').forEach(form => form.addEventListener('submit', async event => {
      event.preventDefault()
      const button = form.querySelector('button')
      button.disabled = true
      try {
        await request(`/api/assignments/${form.dataset.assignmentSubmit}/submissions`, { method: 'POST', body: JSON.stringify({ response: new FormData(form).get('response') }) })
        await loadDashboard()
      } catch (error) { showAuthError(error.message); button.disabled = false }
    }))
  }

  function renderActivity() {
    const today = new Date()
    const days = Array.from({ length: 7 }, (_, index) => {
      const date = new Date(today)
      date.setHours(0, 0, 0, 0)
      date.setDate(today.getDate() - (6 - index))
      const count = dashboard.activity.filter(event => new Date(event.date).toDateString() === date.toDateString()).length
      return { date, count }
    })
    const max = Math.max(1, ...days.map(day => day.count))
    document.querySelector('#activity-chart').innerHTML = days.map(day => `<div class="activity-day"><div class="activity-bar-wrap"><span class="activity-bar" style="height:${day.count ? Math.max(10, day.count / max * 100) : 4}%" title="${day.count} learning activities"></span></div><small>${day.date.toLocaleDateString(undefined, { weekday: 'short' })}</small></div>`).join('')
    document.querySelector('#activity-summary').textContent = `${dashboard.activity.length} learning actions recorded in the last 30 days.`
  }

  function render() { renderCourses(); renderRecent(); renderTasks(); renderCertificates(); renderActivity(); renderAssignments() }

  authForm.addEventListener('submit', async event => {
    event.preventDefault()
    const data = new FormData(authForm)
    const submit = document.querySelector('#dashboard-auth-submit')
    submit.disabled = true
    try {
      const route = authMode === 'signup' ? '/api/accounts' : '/api/sessions'
      const result = await request(route, { method: 'POST', body: JSON.stringify({ name: data.get('name'), email: data.get('email'), password: data.get('password') }) })
      try { localStorage.setItem('testatlas-server-session', 'active') } catch {}
      document.dispatchEvent(new CustomEvent('testatlas:account-changed', { detail: { signedIn: true } }))
      await loadDashboard()
    } catch (error) { showAuthError(error.message) }
    finally { submit.disabled = false }
  })
  document.querySelector('#dashboard-auth-switch').addEventListener('click', () => setAuthMode(authMode === 'login' ? 'signup' : 'login'))
  setAuthMode(new URLSearchParams(location.search).get('mode') === 'signup' ? 'signup' : 'login')
  loadDashboard().catch(error => { auth.hidden = false; content.hidden = true; showAuthError(error.message.includes('Sign in') ? '' : 'Database service unavailable. Please try again later.') })
})()
