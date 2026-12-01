(() => {
  const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, char => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char])
  const state = { courses: [], students: [], assignments: [], submissions: [], certificates: [], reports: [] }
  const status = document.querySelector('#course-admin-status')
  const request = async (path, method = 'GET', data) => {
    const response = await fetch(path, { method, credentials: 'same-origin', headers: data === undefined ? {} : { 'Content-Type': 'application/json' }, body: data === undefined ? undefined : JSON.stringify(data) })
    const result = await response.json().catch(() => ({}))
    if (!response.ok) throw new Error(result.error || `Request failed (${response.status})`)
    return result
  }
  const say = text => { if (status) status.textContent = text }
  const formData = form => Object.fromEntries(new FormData(form).entries())

  function options(select, values, placeholder, getLabel = item => item.title, getValue = item => item.id) {
    if (!select) return
    const selected = select.value
    select.innerHTML = `<option value="">${placeholder}</option>` + values.map(item => `<option value="${escapeHtml(getValue(item))}">${escapeHtml(getLabel(item))}</option>`).join('')
    if (values.some(item => String(getValue(item)) === selected)) select.value = selected
  }

  async function refresh() {
    const [courses, assignments, certificates, reports, overview] = await Promise.all([
      request('/api/admin/courses'), request('/api/admin/assignments'), request('/api/admin/certificates'), request('/api/admin/reports'), request('/api/admin/overview')
    ])
    state.courses = courses.courses || []
    state.assignments = assignments.assignments || []
    state.submissions = assignments.submissions || []
    state.certificates = certificates.certificates || []
    state.students = certificates.students || []
    state.reports = reports.reports || []
    render()
    document.dispatchEvent(new CustomEvent('testatlas:overview-updated', { detail: overview }))
  }

  function render() {
    document.querySelector('#admin-course-list').innerHTML = state.courses.length ? state.courses.map(course => `<tr><td><strong>${escapeHtml(course.title)}</strong><span class="admin-subline">${escapeHtml(course.id)} · ${escapeHtml(course.topic || 'General')}</span></td><td><span class="admin-status ${escapeHtml(course.status)}">${escapeHtml(course.status)}</span></td><td>${escapeHtml(course.difficulty)}</td><td>${course.enrollment_count || 0}</td><td><button class="text-action" data-course-edit="${escapeHtml(course.id)}" type="button">Edit</button><button class="text-action" data-course-syllabus="${escapeHtml(course.id)}" type="button">Syllabus</button><button class="text-action danger" data-course-delete="${escapeHtml(course.id)}" type="button">Delete</button></td></tr>`).join('') : '<tr><td colspan="5" class="admin-empty">Create a course using the form above.</td></tr>'
    options(document.querySelector('#assignment-form [name="course_id"]'), state.courses, 'Select course')
    options(document.querySelector('#certificate-form [name="course_id"]'), state.courses, 'Select course')
    options(document.querySelector('#enrollment-form [name="course_id"]'), state.courses, 'Select course')
    options(document.querySelector('#certificate-form [name="account_id"]'), state.students, 'Select student', item => `${item.name} (${item.email})`)
    options(document.querySelector('#enrollment-form [name="account_id"]'), state.students, 'Select student', item => `${item.name} (${item.email})`)
    document.querySelector('#assignment-list').innerHTML = state.assignments.length ? `<div class="admin-table-wrap"><table><thead><tr><th>ASSIGNMENT</th><th>COURSE</th><th>DUE</th><th>SUBMITTED</th><th>TO REVIEW</th><th>ACTIONS</th></tr></thead><tbody>${state.assignments.map(item => `<tr><td>${escapeHtml(item.title)}<span class="admin-subline">${escapeHtml(item.instructions)}</span></td><td>${escapeHtml(item.course_title)}</td><td>${escapeHtml(item.due_date || '—')}</td><td>${item.submissions || 0}</td><td>${item.pending || 0}</td><td><button type="button" class="text-action danger" data-assignment-delete="${item.id}">Delete</button></td></tr>`).join('')}</tbody></table></div>` : '<p class="admin-empty">No assignments created yet.</p>'
    document.querySelector('#submission-list').innerHTML = state.submissions.length ? state.submissions.map(item => `<article class="submission-card"><div class="admin-message-head"><strong>${escapeHtml(item.assignment_title)}</strong><span>${escapeHtml(item.student_name)} · ${escapeHtml(item.course_title)}</span><time>${escapeHtml(item.submitted_at ? new Date(item.submitted_at).toLocaleString() : '')}</time><span class="admin-status ${escapeHtml(item.status)}">${escapeHtml(item.status)}</span></div><pre>${escapeHtml(item.response)}</pre><form class="review-form" data-submission-review="${item.id}"><label>Grade<input name="grade" value="${escapeHtml(item.grade)}" maxlength="32" placeholder="e.g. 9/10" /></label><label>Feedback<textarea name="feedback" rows="2">${escapeHtml(item.feedback)}</textarea></label><button class="button button-small" type="submit">Save review</button></form></article>`).join('') : '<p class="admin-empty">No student submissions to review.</p>'
    document.querySelector('#certificate-list').innerHTML = state.certificates.length ? state.certificates.map(item => `<tr><td>${escapeHtml(item.student_name)}<span class="admin-subline">${escapeHtml(item.student_email)}</span></td><td>${escapeHtml(item.course_title)}</td><td>${escapeHtml(item.certificate_no)}</td><td>${escapeHtml(item.issued_at ? new Date(item.issued_at).toLocaleDateString() : '')}</td><td><button type="button" class="text-action danger" data-certificate-delete="${item.id}">Revoke</button></td></tr>`).join('') : '<tr><td colspan="5" class="admin-empty">No certificates issued.</td></tr>'
    document.querySelector('#report-list').innerHTML = state.reports.length ? state.reports.map(item => `<tr><td>${escapeHtml(item.title)}</td><td>${escapeHtml(item.status)}</td><td>${item.students || 0}</td><td>${item.average_progress == null ? '—' : `${item.average_progress}%`}</td><td>${item.assignments || 0}</td><td>${item.submissions || 0}</td><td>${item.quiz_attempts || 0}</td></tr>`).join('') : '<tr><td colspan="7" class="admin-empty">No course performance data yet.</td></tr>'
  }

  const courseForm = document.querySelector('#course-form')
  courseForm.addEventListener('submit', async event => {
    event.preventDefault()
    const data = formData(courseForm)
    const original = data.original_id
    delete data.original_id
    try {
      await request(original ? `/api/admin/courses/${encodeURIComponent(original)}` : '/api/admin/courses', original ? 'PUT' : 'POST', data)
      courseForm.reset()
      courseForm.elements.id.disabled = false
      say(original ? 'Course updated.' : 'Course created.')
      await refresh()
    } catch (error) { say(error.message) }
  })
  document.querySelector('#course-form-reset').addEventListener('click', () => { courseForm.reset(); courseForm.elements.id.disabled = false; courseForm.elements.original_id.value = ''; say('') })

  const syllabus = document.querySelector('#syllabus-workspace')
  const moduleList = document.querySelector('#module-list')
  async function openSyllabus(courseId) {
    const { course } = await request(`/api/admin/courses/${encodeURIComponent(courseId)}`)
    syllabus.dataset.courseId = course.id
    document.querySelector('#syllabus-course-title').textContent = course.title
    syllabus.hidden = false
    moduleList.innerHTML = course.modules.length ? course.modules.map(module => `<article class="module-card"><form class="inline-admin-form" data-module-rename="${module.id}"><label>Module<input name="title" required value="${escapeHtml(module.title)}" /></label><button type="submit">Save name</button><button class="text-action danger" data-module-delete="${module.id}" type="button">Delete</button></form><div class="lesson-list">${module.lessons.map(lesson => `<article class="lesson-card"><form class="lesson-edit-form" data-lesson-save="${lesson.id}"><label>Lesson title<input name="title" required value="${escapeHtml(lesson.title)}" /></label><label>Video URL<input name="video_url" value="${escapeHtml(lesson.video_url)}" placeholder="https://…" /></label><label>Lesson content<textarea name="content" rows="3">${escapeHtml(lesson.content)}</textarea></label><button type="submit">Save lesson</button><button type="button" class="text-action danger" data-lesson-delete="${lesson.id}">Delete lesson</button></form><form class="material-upload" data-material-lesson="${lesson.id}"><label>Upload PDF, DOC/DOCX, PPT/PPTX, or video<input type="file" name="file" accept=".pdf,.doc,.docx,.ppt,.pptx,.mp4,.webm,.mov" required /></label><button type="submit">Upload</button></form><ul>${lesson.materials.map(file => `<li><a href="${escapeHtml(file.url)}" target="_blank" rel="noopener">${escapeHtml(file.file_name)}</a><button class="text-action danger" data-material-delete="${file.id}" type="button">Remove</button></li>`).join('')}</ul><form class="quiz-form" data-quiz-lesson="${lesson.id}"><label>Quiz title<input name="title" required placeholder="Lesson check" /></label><label>Questions JSON<textarea name="questions" rows="2" placeholder="[{ &quot;question&quot;: &quot;Question text&quot;, &quot;choices&quot;: [&quot;A&quot;, &quot;B&quot;], &quot;answer&quot;: 0 }]"></textarea></label><button type="submit">Add quiz</button></form>${lesson.quizzes.map(quiz => `<p class="admin-subline">${escapeHtml(quiz.title)} · ${quiz.questions.length} questions <button class="text-action danger" data-quiz-delete="${quiz.id}" type="button">Remove quiz</button></p>`).join('')}</article>`).join('') : '<p class="admin-empty">No lessons in this module yet.</p>'}<form class="inline-admin-form" data-lesson-create="${module.id}"><label>Add lesson<input name="title" required maxlength="160" /></label><button type="submit">Add lesson</button></form></div></article>`).join('') : '<p class="admin-empty">Add a module to start building the syllabus.</p>'
  }
  document.querySelector('#module-form').addEventListener('submit', async event => {
    event.preventDefault()
    try { await request(`/api/admin/courses/${encodeURIComponent(syllabus.dataset.courseId)}/modules`, 'POST', formData(event.currentTarget)); event.currentTarget.reset(); await openSyllabus(syllabus.dataset.courseId) } catch (error) { say(error.message) }
  })
  document.querySelector('#close-syllabus').addEventListener('click', () => { syllabus.hidden = true })

  document.addEventListener('click', async event => {
    const button = event.target.closest('button')
    if (!button) return
    try {
      if (button.dataset.courseEdit) {
        const { course } = await request(`/api/admin/courses/${encodeURIComponent(button.dataset.courseEdit)}`)
        for (const [key, value] of Object.entries(course)) if (courseForm.elements[key]) courseForm.elements[key].value = value ?? ''
        courseForm.elements.original_id.value = course.id
        courseForm.elements.id.disabled = true
        courseForm.scrollIntoView({ behavior: 'smooth', block: 'start' })
      } else if (button.dataset.courseSyllabus) await openSyllabus(button.dataset.courseSyllabus)
      else if (button.dataset.courseDelete && confirm('Delete this course and its syllabus, enrollments, and assessments?')) { await request(`/api/admin/courses/${encodeURIComponent(button.dataset.courseDelete)}`, 'DELETE'); await refresh() }
      else if (button.dataset.assignmentDelete && confirm('Delete this assignment and its submissions?')) { await request(`/api/admin/assignments/${button.dataset.assignmentDelete}`, 'DELETE'); await refresh() }
      else if (button.dataset.certificateDelete && confirm('Revoke this certificate?')) { await request(`/api/admin/certificates/${button.dataset.certificateDelete}`, 'DELETE'); await refresh() }
      else if (button.dataset.quizDelete && confirm('Delete this quiz and its attempts?')) { await request(`/api/admin/quizzes/${button.dataset.quizDelete}`, 'DELETE'); await openSyllabus(syllabus.dataset.courseId) }
      else if (button.dataset.moduleDelete && confirm('Delete this module and its lessons?')) { await request(`/api/admin/modules/${button.dataset.moduleDelete}`, 'DELETE'); await openSyllabus(syllabus.dataset.courseId) }
      else if (button.dataset.lessonDelete && confirm('Delete this lesson and its materials and quizzes?')) { await request(`/api/admin/lessons/${button.dataset.lessonDelete}`, 'DELETE'); await openSyllabus(syllabus.dataset.courseId) }
      else if (button.dataset.materialDelete) { await request(`/api/admin/materials/${button.dataset.materialDelete}`, 'DELETE'); await openSyllabus(syllabus.dataset.courseId) }
      else if (button.dataset.enrollmentDelete && confirm('Remove this enrollment?')) { await request(`/api/admin/enrollments/${button.dataset.enrollmentDelete}`, 'DELETE'); await refreshOverview() }
    } catch (error) { say(error.message) }
  })

  moduleList.addEventListener('submit', async event => {
    event.preventDefault()
    const form = event.target
    try {
      if (form.matches('[data-module-rename]')) await request(`/api/admin/modules/${form.dataset.moduleRename}`, 'PUT', formData(form))
      else if (form.matches('[data-lesson-create]')) await request(`/api/admin/modules/${form.dataset.lessonCreate}/lessons`, 'POST', formData(form))
      else if (form.matches('[data-lesson-save]')) await request(`/api/admin/lessons/${form.dataset.lessonSave}`, 'PUT', formData(form))
      else if (form.matches('[data-quiz-lesson]')) {
        const data = formData(form)
        data.questions = JSON.parse(data.questions || '[]')
        await request(`/api/admin/lessons/${form.dataset.quizLesson}/quizzes`, 'POST', data)
      } else if (form.matches('[data-material-lesson]')) {
        const file = form.elements.file.files[0]
        const response = await fetch(`/api/admin/lessons/${form.dataset.materialLesson}/materials`, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/octet-stream', 'X-Filename': encodeURIComponent(file.name) }, body: file })
        const result = await response.json().catch(() => ({}))
        if (!response.ok) throw new Error(result.error || 'Upload failed')
      } else return
      await openSyllabus(syllabus.dataset.courseId)
      await refresh()
    } catch (error) { say(error.message) }
  })

  document.querySelector('#assignment-form').addEventListener('submit', async event => {
    event.preventDefault()
    const data = formData(event.currentTarget)
    try { await request(`/api/admin/courses/${encodeURIComponent(data.course_id)}/assignments`, 'POST', data); event.currentTarget.reset(); await refresh() } catch (error) { say(error.message) }
  })
  document.querySelector('#submission-list').addEventListener('submit', async event => {
    if (!event.target.matches('[data-submission-review]')) return
    event.preventDefault()
    try { await request(`/api/admin/submissions/${event.target.dataset.submissionReview}`, 'PUT', formData(event.target)); await refresh() } catch (error) { say(error.message) }
  })
  document.querySelector('#certificate-form').addEventListener('submit', async event => {
    event.preventDefault()
    try { await request('/api/admin/certificates', 'POST', formData(event.currentTarget)); event.currentTarget.reset(); say('Certificate issued.'); await refresh() } catch (error) { say(error.message) }
  })
  document.querySelector('#enrollment-form').addEventListener('submit', async event => {
    event.preventDefault()
    try { await request('/api/admin/enrollments', 'POST', formData(event.currentTarget)); event.currentTarget.reset(); await refresh(); await refreshOverview() } catch (error) { say(error.message) }
  })
  document.querySelector('#enrollments-table').addEventListener('submit', async event => {
    if (!event.target.matches('[data-enrollment-progress]')) return
    event.preventDefault()
    try { await request(`/api/admin/enrollments/${event.target.dataset.enrollmentProgress}`, 'PUT', formData(event.target)); await refreshOverview(); say('Progress updated.') } catch (error) { say(error.message) }
  })

  async function refreshOverview() {
    const response = await fetch('/api/admin/overview', { credentials: 'same-origin' })
    if (!response.ok) throw new Error('Could not refresh student records')
    const data = await response.json()
    document.dispatchEvent(new CustomEvent('testatlas:overview-updated', { detail: data }))
  }

  document.addEventListener('testatlas:admin-ready', () => refresh().catch(error => say(error.message)))
  refresh().catch(() => {})
})()
