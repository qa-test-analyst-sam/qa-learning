(() => {
  const catalog = document.querySelector('#course-catalog')
  const homeCatalog = document.querySelector('#featured-course-catalog')
  const search = document.querySelector('#course-search')
  const topic = document.querySelector('#course-topic')
  const difficulty = document.querySelector('#course-difficulty')
  const tool = document.querySelector('#course-tool')
  const reset = document.querySelector('#course-filter-reset')
  const count = document.querySelector('#course-filter-count')
  const empty = document.querySelector('#course-filter-empty')
  const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, char => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char])
  const normalize = value => String(value ?? '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLocaleLowerCase().trim()
  let cards = []

  function createCard(course, compact = false) {
    const card = document.createElement('a')
    const topicName = course.topic || 'General'
    const topicId = topicName.toLocaleLowerCase().replace(/[^a-z0-9]+/g, '-')
    const tools = (course.tools || '').split(',').map(value => value.trim()).filter(Boolean)
    card.className = compact ? 'topic-card' : 'course-catalog-card'
    card.href = `course-view.html?course=${encodeURIComponent(course.id)}`
    card.dataset.courseId = course.id
    card.dataset.topic = topicId
    card.dataset.difficulty = course.difficulty || 'beginner'
    card.dataset.tools = tools.join('|')
    if (compact) {
      card.innerHTML = `<img src="images/test-automation.svg" alt="" loading="lazy" /><span class="topic-count">${escapeHtml((course.difficulty || 'beginner').toUpperCase())} / ${escapeHtml(topicName.toUpperCase())}</span><div><h3>${escapeHtml(course.title)}</h3><p>${escapeHtml(course.description || '')}</p></div><span class="topic-arrow">&rarr;</span>`
    } else {
      card.innerHTML = `<img src="images/test-automation.svg" alt="" loading="lazy" /><span class="course-level course-level-${escapeHtml(course.difficulty || 'beginner')}">${escapeHtml(course.difficulty || 'beginner')} level</span><span class="kicker">${escapeHtml(topicName)}</span><h2>${escapeHtml(course.title)}</h2><p>${escapeHtml(course.description || '')}</p><span class="catalog-link">Open course &rarr;</span>`
    }
    return card
  }

  function filterCourses() {
    if (!catalog) return
    const query = normalize(search.value)
    const selectedTopic = topic.value
    const selectedDifficulty = difficulty.value
    const selectedTool = tool.value
    let visible = 0
    cards.forEach(card => {
      const matches = (!query || normalize(`${card.innerText} ${card.dataset.tools || ''}`).includes(query)) &&
        (!selectedTopic || card.dataset.topic === selectedTopic) &&
        (!selectedDifficulty || card.dataset.difficulty === selectedDifficulty) &&
        (!selectedTool || (card.dataset.tools || '').toLocaleLowerCase().split('|').includes(selectedTool))
      card.hidden = !matches
      if (matches) visible += 1
    })
    count.textContent = `Showing ${visible} of ${cards.length} courses`
    empty.hidden = visible > 0
    if (cards.length && !visible) empty.textContent = 'No courses match these filters. Try another search or clear filters.'
  }

  function addFilterOption(select, value, label) {
    const option = document.createElement('option')
    option.value = value
    option.textContent = label
    select.append(option)
  }

  if (catalog) {
    search.addEventListener('input', filterCourses)
    ;[topic, difficulty, tool].forEach(select => select.addEventListener('change', filterCourses))
    reset.addEventListener('click', () => {
      search.value = ''
      topic.value = ''
      difficulty.value = ''
      tool.value = ''
      filterCourses()
      search.focus()
    })
  }

  if (homeCatalog) homeCatalog.innerHTML = '<p class="course-feed-status">Loading published courses...</p>'
  if (catalog) empty.hidden = true

  fetch('/api/courses', { credentials: 'same-origin' })
    .then(response => {
      if (!response.ok) throw new Error('Course catalog unavailable')
      return response.json()
    })
    .then(({ courses = [] }) => {
      courses.forEach(course => {
        const topicId = (course.topic || 'general').toLocaleLowerCase().replace(/[^a-z0-9]+/g, '-')
        if (catalog && ![...topic.options].some(option => option.value === topicId)) addFilterOption(topic, topicId, course.topic || 'General')
        if (catalog) catalog.append(createCard(course))
        if (homeCatalog) homeCatalog.append(createCard(course, true))
      })
      if (homeCatalog) homeCatalog.querySelector('.admin-empty')?.remove()
      if (catalog) {
        cards = [...catalog.querySelectorAll('.course-catalog-card')]
        const tools = [...new Set(cards.flatMap(card => card.dataset.tools.split('|').filter(Boolean)))].sort((a, b) => a.localeCompare(b))
        tools.forEach(name => addFilterOption(tool, name.toLocaleLowerCase(), name))
        if (!cards.length) {
          empty.textContent = 'No published courses yet. Courses published by an administrator will appear here.'
          empty.hidden = false
          count.textContent = '0 courses'
        } else filterCourses()
      }
      if (homeCatalog && !courses.length) homeCatalog.innerHTML = '<p class="course-feed-status">No published courses yet. Check back soon.</p>'
    })
    .catch(() => {
      if (catalog) {
        empty.textContent = 'The course catalog is unavailable right now. Please try again later.'
        empty.hidden = false
        count.textContent = 'Courses unavailable'
      }
      if (homeCatalog) homeCatalog.innerHTML = '<p class="course-feed-status">Published courses are temporarily unavailable.</p>'
    })
})()
