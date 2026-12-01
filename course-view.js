(() => {
  const container = document.querySelector('#managed-course-content')
  const courseId = new URLSearchParams(location.search).get('course')
  const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, char => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char])
  const safeVideoUrl = value => {
    try {
      const url = new URL(value, location.origin)
      return ['http:', 'https:'].includes(url.protocol) ? url.href : ''
    } catch { return '' }
  }

  async function request(path, method = 'GET', data) {
    const response = await fetch(path, { method, credentials: 'same-origin', headers: data === undefined ? {} : { 'Content-Type': 'application/json' }, body: data === undefined ? undefined : JSON.stringify(data) })
    const result = await response.json().catch(() => ({}))
    if (!response.ok) throw new Error(result.error || `Request failed (${response.status})`)
    return result
  }

  function renderQuiz(quiz) {
    return `<form class="managed-quiz" data-quiz-id="${quiz.id}"><h4>${escapeHtml(quiz.title)}</h4>${quiz.questions.map((question, index) => `<fieldset><legend>${index + 1}. ${escapeHtml(question.question)}</legend>${question.choices.map((choice, choiceIndex) => `<label><input type="radio" name="question-${index}" value="${choiceIndex}" required /> ${escapeHtml(choice)}</label>`).join('')}</fieldset>`).join('')}<button class="button button-small" type="submit">Submit quiz</button><span class="managed-quiz-result" role="status"></span></form>`
  }

  function render(course) {
    document.title = `${course.title} | TestAtlas`
    const lessons = course.modules.flatMap(module => module.lessons)
    container.innerHTML = `<section class="managed-course-hero"><p class="kicker">${escapeHtml(course.topic || 'QA COURSE')} · ${escapeHtml(course.difficulty)}</p><h1>${escapeHtml(course.title)}</h1><p>${escapeHtml(course.description)}</p><div class="managed-course-meta"><span>Instructor: ${escapeHtml(course.instructor || 'TestAtlas')}</span><span>Duration: ${escapeHtml(course.duration || 'Self-paced')}</span><span>${escapeHtml(course.price_type)}</span></div>${course.prerequisites ? `<p><strong>Prerequisites:</strong> ${escapeHtml(course.prerequisites)}</p>` : ''}${course.objectives ? `<p><strong>Learning objectives:</strong> ${escapeHtml(course.objectives)}</p>` : ''}<button class="button" id="managed-enroll" type="button" ${course.enrolled ? 'disabled' : ''}>${course.enrolled ? 'Enrolled' : 'Enroll in course →'}</button><span class="managed-enroll-status" id="managed-enroll-status" role="status"></span></section><section class="managed-course-outline">${course.modules.map(module => `<article class="managed-module"><h2>${escapeHtml(module.title)}</h2>${module.lessons.map(lesson => `<section class="managed-lesson"><h3>${escapeHtml(lesson.title)}</h3><button class="lesson-complete" type="button" data-lesson-complete="${lesson.id}" ${lesson.completed ? 'disabled' : ''}>${lesson.completed ? 'Completed' : 'Mark complete'}</button><span class="lesson-complete-status" role="status"></span>${lesson.content ? `<div class="managed-lesson-content">${escapeHtml(lesson.content)}</div>` : ''}${safeVideoUrl(lesson.video_url) ? `<a class="managed-video-link" href="${escapeHtml(safeVideoUrl(lesson.video_url))}" target="_blank" rel="noopener">Watch video lesson ↗</a>` : ''}${lesson.materials.length ? `<div class="managed-materials">${lesson.materials.map(file => `<a href="${escapeHtml(file.url)}">Download ${escapeHtml(file.file_name)} (${Math.ceil(file.size / 1024)} KB)</a>`).join('')}</div>` : ''}${lesson.quizzes.map(renderQuiz).join('')}</section>`).join('')}</article>`).join('') || '<p class="managed-course-error">Course lessons are being prepared.</p>'}</section>`

    document.querySelector('#managed-enroll').addEventListener('click', async () => {
      const status = document.querySelector('#managed-enroll-status')
      try { await request('/api/enrollments', 'POST', { courseId: course.id, courseTitle: course.title }); await loadCourse() }
      catch (error) { status.textContent = error.message }
    })
    container.querySelectorAll('[data-lesson-complete]').forEach(button => button.addEventListener('click', async () => {
      const feedback = button.nextElementSibling
      button.disabled = true
      try { await request(`/api/lessons/${button.dataset.lessonComplete}/complete`, 'POST', {}); await loadCourse() }
      catch (error) { feedback.textContent = error.message; button.disabled = false }
    }))
    container.querySelectorAll('[data-quiz-id]').forEach(form => form.addEventListener('submit', async event => {
      event.preventDefault()
      const answers = [...form.querySelectorAll('fieldset')].map((_, index) => Number(new FormData(form).get(`question-${index}`)))
      const result = form.querySelector('.managed-quiz-result')
      try {
        const score = await request(`/api/quizzes/${form.dataset.quizId}/attempts`, 'POST', { answers })
        result.textContent = `Score: ${score.score} / ${score.total}`
      } catch (error) { result.textContent = error.message }
    }))
  }

  async function loadCourse() {
    const result = await request(`/api/courses/${encodeURIComponent(courseId)}`)
    render(result.course)
  }
  if (!courseId) { container.innerHTML = '<p class="managed-course-error">No course was selected.</p>'; return }
  loadCourse().catch(error => { container.innerHTML = `<p class="managed-course-error">${escapeHtml(error.message)}</p>` })
})()
