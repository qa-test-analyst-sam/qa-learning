(() => {
  const catalog = document.querySelector('#course-catalog')
  if (!catalog) return

  const cards = [...catalog.querySelectorAll('.course-catalog-card')]
  const search = document.querySelector('#course-search')
  const topic = document.querySelector('#course-topic')
  const difficulty = document.querySelector('#course-difficulty')
  const tool = document.querySelector('#course-tool')
  const reset = document.querySelector('#course-filter-reset')
  const count = document.querySelector('#course-filter-count')
  const empty = document.querySelector('#course-filter-empty')

  const tools = [...new Set(cards.flatMap(card => (card.dataset.tools || '').split('|').filter(Boolean)))].sort((a, b) => a.localeCompare(b))
  cards.forEach(card => {
    const level = document.createElement('span')
    level.className = `course-level course-level-${card.dataset.difficulty}`
    level.textContent = `${card.dataset.difficulty} level`
    card.querySelector('.kicker')?.before(level)
  })

  tools.forEach(name => {
    const option = document.createElement('option')
    option.value = name.toLocaleLowerCase()
    option.textContent = name
    tool.append(option)
  })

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
