(() => {
  const progressKey = 'testatlas-learning-progress'
  const accountKey = 'testatlas-demo-account'
  const state = (() => {
    try { return JSON.parse(localStorage.getItem(progressKey)) || {} } catch { return {} }
  })()
  state.courses ||= []
  state.recentVideos ||= []
  state.activity ||= []
  state.tasks ||= []

  const save = () => {
    try { localStorage.setItem(progressKey, JSON.stringify(state)) } catch {}
  }
  const escapeHtml = value => String(value).replace(/[&<>"']/g, char => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char])
  const addActivity = (type, detail) => {
    state.activity.push({ type, detail, date: new Date().toISOString() })
    state.activity = state.activity.slice(-100)
    save()
  }
  const account = (() => {
    try { return JSON.parse(localStorage.getItem(accountKey)) || {} } catch { return {} }
  })()
  const firstName = account.name?.trim().split(/\s+/)[0]
  document.querySelector('#student-name').textContent = firstName ? `, ${firstName}` : ''

  const courseList = document.querySelector('#enrolled-courses')
  const taskList = document.querySelector('#upcoming-work')
  const recentList = document.querySelector('#recent-videos')
  const certList = document.querySelector('#certificates-list')
  const courseTasks = {
    'manual-testing': [['assessment', 'Manual testing knowledge check'], ['assignment', 'Write a test case and bug report']],
    'api-testing': [['assessment', 'API fundamentals quiz'], ['assignment', 'Validate a sample API response']],
    'test-automation': [['assessment', 'Browser automation check-in'], ['assignment', 'Build a stable Playwright test']],
    'sql-testing': [['assessment', 'SQL basics quiz'], ['assignment', 'Validate related records with a join']],
    'claude-ai-testing': [['assessment', 'AI in QA knowledge check'], ['assignment', 'Review AI-generated test ideas']]
  }

  function renderCourses() {
    const active = state.courses.filter(course => course.progress < 100)
    const complete = state.courses.filter(course => course.progress >= 100)
    document.querySelector('#stat-in-progress').textContent = active.length
    document.querySelector('#stat-completed').textContent = complete.length
    document.querySelector('#stat-certificates').textContent = complete.length
    document.querySelector('#stat-time').textContent = `${Math.floor((state.activity.length * 8) / 60)}h`
    if (!state.courses.length) {
      courseList.innerHTML = '<div class="dashboard-empty"><span>＋</span><strong>Your learning journey starts here</strong><p>Enroll in a course to see progress and lessons here.</p><a class="button button-small" href="courses.html#course-catalog">Explore courses <span>→</span></a></div>'
      return
    }
    courseList.innerHTML = state.courses.map(course => {
      const progress = Math.max(0, Math.min(100, Number(course.progress) || 0))
      const nextLesson = Math.min(5, (course.completedLessons || 0) + 1)
      return `<article class="enrolled-course"><div class="course-card-mark">${escapeHtml((course.title || 'Q').slice(0, 1))}</div><div class="enrolled-course-main"><div class="enrolled-course-title"><div><span class="course-status">${progress >= 100 ? 'COMPLETED' : 'IN PROGRESS'}</span><h3>${escapeHtml(course.title)}</h3></div><strong>${progress}%</strong></div><div class="progress-track"><span style="width:${progress}%"></span></div><div class="course-card-actions">${progress >= 100 ? `<a class="text-button" href="${escapeHtml(course.href)}">Review course →</a>` : `<a class="button button-small" href="${escapeHtml(course.href)}#course-videos" data-continue-course="${escapeHtml(course.id)}">Continue learning <span>→</span></a><button class="lesson-complete-button" type="button" data-complete-course="${escapeHtml(course.id)}">Mark lesson ${nextLesson} complete</button>`}</div></div></article>`
    }).join('')
    courseList.querySelectorAll('[data-complete-course]').forEach(button => button.addEventListener('click', () => {
      const course = state.courses.find(item => item.id === button.dataset.completeCourse)
      if (!course) return
      course.completedLessons = Math.min(5, (course.completedLessons || 0) + 1)
      course.progress = course.completedLessons * 20
      course.updatedAt = new Date().toISOString()
      try {
        const account = JSON.parse(localStorage.getItem('testatlas-demo-account') || '{}')
        const email = account.email || 'guest@local.test'
        const enrollments = JSON.parse(localStorage.getItem('testatlas-admin-enrollments') || '[]')
        const enrollment = enrollments.find(item => item.courseId === course.id && item.studentEmail?.toLowerCase() === email.toLowerCase())
        if (enrollment) enrollment.progress = course.progress
        localStorage.setItem('testatlas-admin-enrollments', JSON.stringify(enrollments))
      } catch {}
      addActivity('lesson', `${course.title}: lesson ${course.completedLessons}`)
      renderAll()
    }))
    courseList.querySelectorAll('[data-continue-course]').forEach(link => link.addEventListener('click', () => {
      const course = state.courses.find(item => item.id === link.dataset.continueCourse)
      if (course) { course.lastOpened = new Date().toISOString(); addActivity('continue', course.title) }
    }))
  }

  function renderRecent() {
    if (!state.recentVideos.length) {
      recentList.innerHTML = '<p class="empty-inline">Videos you open from a course will appear here.</p>'
      return
    }
    recentList.innerHTML = state.recentVideos.map(video => `<a class="recent-video" href="${escapeHtml(video.href ? `${video.href}#course-videos` : 'courses.html#course-catalog')}"><span class="recent-play">▶</span><span><strong>${escapeHtml(video.title)}</strong><small>${escapeHtml(video.course || 'QA learning')} · ${new Date(video.watchedAt).toLocaleDateString()}</small></span><span class="recent-arrow">↗</span></a>`).join('')
  }

  function renderTasks() {
    const tasks = []
    state.courses.forEach(course => (courseTasks[course.id] || [['assessment', `${course.title} course check-in`], ['assignment', `Practice: ${course.title}`]]).forEach(([type, title], index) => {
      const id = `${course.id}:${index}`
      if (state.tasks.includes(id)) return
      const due = new Date()
      due.setDate(due.getDate() + (index ? 7 : 3))
      tasks.push({ id, type, title, course: course.title, due })
    }))
    if (!tasks.length) {
      taskList.innerHTML = '<p class="empty-inline">Enroll in a course to see its upcoming practice and assessments.</p>'
      return
    }
    taskList.innerHTML = tasks.map(task => `<article class="work-item"><span class="work-icon ${task.type}">${task.type === 'assessment' ? '✓' : '↗'}</span><div><small>${task.type.toUpperCase()} · ${escapeHtml(task.course)}</small><strong>${escapeHtml(task.title)}</strong><span>Suggested by ${task.due.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })}</span><button type="button" data-complete-task="${escapeHtml(task.id)}">Mark complete</button></div></article>`).join('')
    taskList.querySelectorAll('[data-complete-task]').forEach(button => button.addEventListener('click', () => {
      state.tasks.push(button.dataset.completeTask)
      addActivity('task', 'Completed a course activity')
      renderAll()
    }))
  }

  function renderCertificates() {
    const complete = state.courses.filter(course => course.progress >= 100)
    certList.innerHTML = complete.length ? complete.map(course => `<article class="certificate-item"><span>✦</span><div><strong>${escapeHtml(course.title)}</strong><small>Course completion certificate</small></div><span class="certificate-earned">EARNED</span></article>`).join('') : '<div class="certificate-empty"><span>✦</span><p>Finish a course to earn your first certificate.</p></div>'
  }

  function renderActivity() {
    const today = new Date()
    const days = Array.from({ length: 7 }, (_, index) => {
      const date = new Date(today)
      date.setHours(0, 0, 0, 0)
      date.setDate(today.getDate() - (6 - index))
      const count = state.activity.filter(event => {
        const eventDate = new Date(event.date)
        return eventDate.toDateString() === date.toDateString()
      }).length
      return { date, count }
    })
    const max = Math.max(1, ...days.map(day => day.count))
    document.querySelector('#activity-chart').innerHTML = days.map(day => `<div class="activity-day"><div class="activity-bar-wrap"><span class="activity-bar" style="height:${day.count ? Math.max(10, (day.count / max) * 100) : 4}%" title="${day.count} learning activities"></span></div><small>${day.date.toLocaleDateString(undefined, { weekday: 'short' })}</small></div>`).join('')
    document.querySelector('#activity-summary').textContent = `${state.activity.length} learning actions recorded in this browser.`
  }

  function renderAll() {
    save()
    renderCourses()
    renderRecent()
    renderTasks()
    renderCertificates()
    renderActivity()
  }
  renderAll()
})()
