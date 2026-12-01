(() => {
  const catalog = document.querySelector('#course-catalog')
  if (!catalog) return

  let cards = [...catalog.querySelectorAll('.course-catalog-card')]
  const search = document.querySelector('#course-search')
  const topic = document.querySelector('#course-topic')
  const difficulty = document.querySelector('#course-difficulty')
  const tool = document.querySelector('#course-tool')
  const reset = document.querySelector('#course-filter-reset')
  const count = document.querySelector('#course-filter-count')
  const empty = document.querySelector('#course-filter-empty')
  const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, char => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char])

  const topicNames = new Map([...topic.options].map(option => [option.value, option.textContent]))
  function addLevelBadge(card) {
    const level = document.createElement('span')
    level.className = `course-level course-level-${card.dataset.difficulty}`
    level.textContent = `${card.dataset.difficulty} level`
    card.querySelector('.kicker')?.before(level)
  }
  cards.forEach(addLevelBadge)

  function refreshFilterOptions() {
    const chosenTool = tool.value
    const tools = [...new Set(cards.flatMap(card => (card.dataset.tools || '').split('|').filter(Boolean)))].sort((a, b) => a.localeCompare(b))
    tool.innerHTML = '<option value="">All tools</option>' + tools.map(name => `<option value="${escapeHtml(name.toLocaleLowerCase())}">${escapeHtml(name)}</option>`).join('')
    if (tools.some(name => name.toLocaleLowerCase() === chosenTool)) tool.value = chosenTool
  }
  refreshFilterOptions()

  fetch('/api/courses', { credentials: 'same-origin' }).then(response => response.ok ? response.json() : { courses: [] }).then(({ courses = [] }) => {
    courses.forEach(course => {
      if (catalog.querySelector(`[data-course-id="${CSS.escape(course.id)}"], a[href$="course-${CSS.escape(course.id)}.html"]`)) return
      const topicId = (course.topic || 'other').toLocaleLowerCase().replace(/[^a-z0-9]+/g, '-')
      if (!topicNames.has(topicId)) {
        const option = document.createElement('option')
        option.value = topicId
        option.textContent = course.topic || 'Other'
        topic.append(option)
        topicNames.set(topicId, option.textContent)
      }
      const card = document.createElement('a')
      card.className = 'course-catalog-card'
      card.href = `course-view.html?course=${encodeURIComponent(course.id)}`
      card.dataset.courseId = course.id
      card.dataset.topic = topicId
      card.dataset.difficulty = course.difficulty
      card.dataset.tools = (course.tools || '').split(',').map(value => value.trim()).filter(Boolean).join('|')
      card.innerHTML = `<img src="images/test-automation.svg" alt="" loading="lazy" /><span class="kicker">${escapeHtml(course.topic || 'QA COURSE')}</span><h2>${escapeHtml(course.title)}</h2><p>${escapeHtml(course.description || '')}</p><span class="catalog-link">Open course &rarr;</span>`
      addLevelBadge(card)
      catalog.append(card)
    })
    cards = [...catalog.querySelectorAll('.course-catalog-card')]
    refreshFilterOptions()
    filterCourses()
  }).catch(() => {})

  const normalize = value => value.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLocaleLowerCase().trim()

  function filterCourses() {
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
  }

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

  filterCourses()
})()
