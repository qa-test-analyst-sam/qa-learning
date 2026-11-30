const modal = document.querySelector('#signup-modal')
const signupForm = document.querySelector('#signup-form')
const modalClose = document.querySelector('#modal-close')
let pendingVideo = null
const sessionKey = 'testatlas-server-session'
let pendingEnrollment = false
let authMode = 'signup'

async function apiRequest(path, options = {}) {
  const response = await fetch(path, { credentials: 'same-origin', ...options, headers: { 'Content-Type': 'application/json', ...(options.headers || {}) } })
  const payload = await response.json().catch(() => ({}))
  if (!response.ok) throw new Error(payload.error || `Request failed (${response.status})`)
  return payload
}

function courseDetails() {
  const slug = location.pathname.split('/').pop()?.replace(/^course-/, '').replace(/\.html$/, '')
  const title = document.querySelector('.course-body h2')?.textContent?.trim()
  return slug && title ? { id: slug, title, href: location.pathname.split('/').pop() } : null
}

async function enrollCurrentCourse() {
  const course = courseDetails()
  if (!course) return false
  await apiRequest('/api/enrollments', { method: 'POST', body: JSON.stringify({ courseId: course.id, courseTitle: course.title }) })
  return true
}

const siteRoot = location.pathname.includes('/blogs/') ? '../' : ''
function addDashboardNavigation() {
  const header = document.querySelector('.topbar')
  const nav = header?.querySelector('nav')
  if (!header || !nav) return
  nav.setAttribute('aria-label', 'Main navigation')
  nav.replaceChildren(...[
    ['All Courses', `${siteRoot}courses.html#course-catalog`],
    ['Learning library', `${siteRoot}index.html#library`],
    ['Blog', `${siteRoot}blog.html`],
    ['Contact', `${siteRoot}contact.html`]
  ].map(([label, href]) => {
    const link = document.createElement('a')
    link.textContent = label
    link.href = href
    return link
  }))

  let accountControl = header.querySelector(':scope > .account-control')
  if (!accountControl) {
    const existingAction = header.querySelector(':scope > .button')
    accountControl = document.createElement('div')
    accountControl.className = 'account-control'
    if (existingAction) existingAction.replaceWith(accountControl)
    else header.append(accountControl)
  }
  showAccountControl(false)

  function showAccountControl(signedIn) {
    if (signedIn) {
      accountControl.innerHTML = `<details class="account-menu"><summary>My Account</summary><div class="account-menu-panel"><a href="${siteRoot}dashboard.html">Dashboard</a><a href="#" data-account-logout>Logout</a></div></details>`
      accountControl.querySelector('[data-account-logout]').addEventListener('click', async event => {
        event.preventDefault()
        try { await apiRequest('/api/logout', { method: 'POST', body: '{}' }) } catch {}
        try { localStorage.removeItem(sessionKey) } catch {}
        location.assign(`${siteRoot}index.html`)
      })
      return
    }
    accountControl.innerHTML = '<button class="button button-small create-account-button" type="button">Create account</button>'
    accountControl.querySelector('.create-account-button').addEventListener('click', () => {
      if (modal) openSignup()
      else location.assign(`${siteRoot}dashboard.html?mode=signup`)
    })
  }

  fetch('/api/me', { credentials: 'same-origin' }).then(response => response.json().then(payload => ({ response, payload }))).then(({ response, payload }) => {
    showAccountControl(response.ok && Boolean(payload.account))
  }).catch(() => showAccountControl(false))

  document.addEventListener('testatlas:account-changed', event => showAccountControl(Boolean(event.detail?.signedIn)))
  const course = courseDetails()
  const facts = document.querySelector('.course-facts')
  if (course && facts && !document.querySelector('[data-course-enroll]')) {
    const actions = document.createElement('div')
    actions.className = 'dashboard-course-actions'
    actions.innerHTML = '<button class="button button-small" type="button" data-course-enroll>Enroll in course <span>+</span></button><a href="dashboard.html">View learning dashboard →</a>'
    facts.after(actions)
  }
}

addDashboardNavigation()
document.querySelector('[data-course-enroll]')?.addEventListener('click', async event => {
  const button = event.currentTarget
  button.disabled = true
  try {
    await enrollCurrentCourse()
    button.textContent = 'Enrolled ✓'
  } catch (error) {
    button.disabled = false
    pendingEnrollment = true
    openSignup()
    if (!error.message.includes('Sign in') && !error.message.includes('Create an account')) showAuthMessage(error.message)
  }
})

function accountExists() {
  try { return localStorage.getItem(sessionKey) === 'active' } catch { return false }
}

function showAuthMessage(message) {
  const form = document.querySelector('#signup-form')
  if (!form) return
  let note = form.querySelector('.auth-message')
  if (!note) {
    note = document.createElement('p')
    note.className = 'auth-message'
    note.setAttribute('role', 'status')
    form.prepend(note)
  }
  note.textContent = message
}

function setAuthMode(mode) {
  authMode = mode
  const title = document.querySelector('#signup-title')
  const nameInput = document.querySelector('#signup-name')
  const nameLabel = document.querySelector('label[for="signup-name"]')
  const password = document.querySelector('#signup-password')
  const submit = signupForm?.querySelector('button[type="submit"]')
  const switcher = signupForm?.querySelector('.auth-switch')
  const description = document.querySelector('.signup-description')
  if (title) title.textContent = mode === 'signup' ? 'Create your free account' : 'Sign in to your account'
  if (description) description.textContent = mode === 'signup' ? 'Create an account to enroll in courses and save your learning progress.' : 'Sign in to continue learning with your saved courses and progress.'
  if (nameInput) { nameInput.required = mode === 'signup'; nameInput.hidden = mode === 'login' }
  if (nameLabel) nameLabel.hidden = mode === 'login'
  if (password) password.minLength = mode === 'signup' ? 8 : 1
  const passwordLabel = document.querySelector('label[for="signup-password"]')
  if (passwordLabel) passwordLabel.textContent = mode === 'signup' ? 'Create a password' : 'Password'
  if (submit) submit.innerHTML = mode === 'signup' ? 'Create account <span>→</span>' : 'Sign in <span>→</span>'
  if (switcher) switcher.textContent = mode === 'signup' ? 'Already have an account? Sign in' : 'New to TestAtlas? Create an account'
  const note = signupForm?.querySelector('.auth-message')
  if (note) note.textContent = ''
}

function openSignup() {
  if (!modal) return
  modal.hidden = false
  setAuthMode('signup')
  document.body.style.overflow = 'hidden'
  document.querySelector('#signup-name')?.focus()
}

function closeSignup() {
  if (!modal) return
  modal.hidden = true
  document.body.style.overflow = ''
}

function videoUrl(button) {
  return button.dataset.videoUrl || `https://www.youtube.com/results?search_query=${encodeURIComponent(button.dataset.search || button.dataset.title || 'QA testing tutorial')}`
}

function openVideo(button) {
  if (accountExists()) {
    const course = courseDetails()
    apiRequest('/api/videos/recent', { method: 'POST', body: JSON.stringify({ title: button.dataset.title || 'Course video', courseId: course?.id || '', courseTitle: course?.title || 'QA learning', courseHref: course?.href || '' }) }).catch(() => {})
  }
  const videoWindow = window.open(videoUrl(button), '_blank')
  if (videoWindow) videoWindow.opener = null
  else window.location.assign(videoUrl(button))
}

function unlockTutorials() {
  document.querySelectorAll('.gated-video').forEach(button => {
    button.classList.add('unlocked')
    button.setAttribute('aria-label', `Watch ${button.dataset.title || 'course video'}`)
    const accessText = button.querySelector('.course-video-access')
    if (accessText) accessText.textContent = 'Watch lesson'
    const lock = button.querySelector('.video-lock, .video-mini-lock, i')
    if (lock) lock.textContent = '↗'
  })
  document.querySelectorAll('.join-trigger').forEach(button => {
    if (button.matches('button')) button.textContent = 'Tutorial access unlocked ✓'
  })
}

document.querySelectorAll('.join-trigger').forEach(button => button.addEventListener('click', openSignup))
document.querySelectorAll('.gated-video').forEach(button => button.addEventListener('click', () => {
  if (accountExists()) {
    openVideo(button)
    return
  }
  pendingVideo = button
  openSignup()
}))
modalClose?.addEventListener('click', closeSignup)
modal?.addEventListener('click', event => { if (event.target === modal) closeSignup() })
document.addEventListener('keydown', event => { if (event.key === 'Escape' && modal && !modal.hidden) closeSignup() })
signupForm?.addEventListener('submit', event => {
  event.preventDefault()
  const formData = new FormData(signupForm)
  const button = signupForm.querySelector('button[type="submit"]')
  if (button) button.disabled = true
  const route = authMode === 'signup' ? '/api/accounts' : '/api/sessions'
  apiRequest(route, { method: 'POST', body: JSON.stringify({ name: formData.get('name'), email: formData.get('email'), password: formData.get('password') }) }).then(async result => {
    try { localStorage.setItem(sessionKey, 'active') } catch {}
    document.dispatchEvent(new CustomEvent('testatlas:account-changed', { detail: { signedIn: true } }))
    unlockTutorials()
    if (pendingEnrollment) {
      pendingEnrollment = false
      try {
        await enrollCurrentCourse()
        const enrollButton = document.querySelector('[data-course-enroll]')
        if (enrollButton) { enrollButton.disabled = false; enrollButton.textContent = 'Enrolled ✓' }
      } catch (error) {
        showAuthMessage(error.message)
        return
      }
    }
    closeSignup()
    const video = pendingVideo
    pendingVideo = null
    if (video) openVideo(video)
  }).catch(error => {
    showAuthMessage(error.message)
    if (error.message.includes('already exists')) setAuthMode('login')
  }).finally(() => { if (button) button.disabled = false })
})
if (signupForm && !signupForm.querySelector('.auth-switch')) {
  const switcher = document.createElement('button')
  switcher.type = 'button'
  switcher.className = 'auth-switch'
  switcher.textContent = 'Already have an account? Sign in'
  switcher.addEventListener('click', () => setAuthMode(authMode === 'signup' ? 'login' : 'signup'))
  signupForm.append(switcher)
}
if (accountExists()) unlockTutorials()

const menuToggle = document.querySelector('#menu-toggle')
menuToggle?.addEventListener('click', event => {
  const nav = document.querySelector('#main-nav')
  if (!nav) return
  const expanded = event.currentTarget.getAttribute('aria-expanded') === 'true'
  event.currentTarget.setAttribute('aria-expanded', String(!expanded))
  event.currentTarget.setAttribute('aria-label', expanded ? 'Open menu' : 'Close menu')
  nav.classList.toggle('menu-open', !expanded)
})
document.querySelectorAll('#main-nav a').forEach(link => link.addEventListener('click', () => {
  document.querySelector('#main-nav')?.classList.remove('menu-open')
  menuToggle?.setAttribute('aria-expanded', 'false')
}))

document.querySelector('#contact-form')?.addEventListener('submit', event => {
  event.preventDefault()
  const form = event.currentTarget
  const formData = new FormData(form)
  const note = document.querySelector('#contact-note')
  apiRequest('/api/contact', { method: 'POST', body: JSON.stringify({ name: formData.get('name'), email: formData.get('email'), message: formData.get('message') }) }).then(() => {
    form.reset()
    if (note) { note.textContent = 'Thanks for reaching out! Your message has been sent.'; note.classList.add('success-note') }
  }).catch(error => { if (note) { note.textContent = error.message; note.classList.add('error-note') } })
})

const chatPanel = document.querySelector('#chat-panel')
const chatToggle = document.querySelector('#chat-toggle')
const chatMessages = document.querySelector('#chat-messages')
const chatForm = document.querySelector('#chat-form')
const chatInput = document.querySelector('#chat-input')
if (chatPanel && chatToggle && chatMessages && chatForm && chatInput) {
  chatToggle.addEventListener('click', () => {
    const open = chatPanel.hidden
    chatPanel.hidden = !open
    chatToggle.setAttribute('aria-expanded', String(open))
    chatToggle.querySelector('span:last-child').textContent = open ? 'Close guide' : 'Ask our guide'
    if (open) chatInput.focus()
  })
  function addBubble(text, kind) {
    const bubble = document.createElement('div')
    bubble.className = `bubble ${kind === 'user' ? 'user-bubble' : 'bot-bubble'}`
    bubble.textContent = text
    chatMessages.append(bubble)
    chatMessages.scrollTop = chatMessages.scrollHeight
  }
  function answerQuestion(text) {
    const message = text.toLowerCase()
    if (/where|start|topic|learn/.test(message)) return 'Start with Manual Testing, then explore Automation, API Testing, or Performance testing. Each course has a focused guide.'
    if (/account|video|tutorial|watch/.test(message)) return accountExists() ? 'Your tutorial access is unlocked. Open a course and choose one of its video lessons.' : 'Course video lessons are available after creating the free demo account.'
    if (/document|download|template|free|guide/.test(message)) return 'All documents and templates in the Learning Library are free to read and download without an account.'
    if (/contact|email|help|team/.test(message)) return 'Use the Contact section at the bottom of the page or email hello@testatlas.example.'
    if (/blog|article/.test(message)) return 'Visit the Blog for practical notes on test strategy, bug reports, and exploratory testing.'
    return 'I can point you to QA courses, free documents, tutorial access, blog articles, or contact details. What would you like to explore?'
  }
  function submitChat(text) {
    const cleaned = text.trim()
    if (!cleaned) return
    addBubble(cleaned, 'user')
    addBubble(answerQuestion(cleaned), 'bot')
  }
  chatForm.addEventListener('submit', event => {
    event.preventDefault()
    submitChat(chatInput.value)
    chatInput.value = ''
  })
  document.querySelectorAll('.quick-replies button').forEach(button => button.addEventListener('click', () => submitChat(button.dataset.question)))
}

document.querySelector('#year')?.replaceChildren(String(new Date().getFullYear()))

const heroSlider = document.querySelector('#home-slider')
if (heroSlider) {
  const slides = [...heroSlider.querySelectorAll('.hero-slide')]
  const dots = [...heroSlider.querySelectorAll('[data-go-to]')]
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  let activeSlide = Math.max(0, slides.findIndex(slide => slide.classList.contains('is-active')))
  let timer

  function showSlide(index) {
    if (!slides.length) return
    activeSlide = (index + slides.length) % slides.length
    slides.forEach((slide, i) => {
      const active = i === activeSlide
      slide.classList.toggle('is-active', active)
      slide.setAttribute('aria-hidden', String(!active))
    })
    dots.forEach((dot, i) => dot.setAttribute('aria-current', String(i === activeSlide)))
  }

  function stopRotation() {
    window.clearInterval(timer)
  }

  function startRotation() {
    stopRotation()
    if (!reducedMotion && !document.hidden && !heroSlider.matches(':hover, :focus-within')) {
      timer = window.setInterval(() => showSlide(activeSlide + 1), 6000)
    }
  }

  heroSlider.querySelectorAll('[data-direction]').forEach(button => button.addEventListener('click', () => {
    showSlide(activeSlide + (button.dataset.direction === 'next' ? 1 : -1))
    startRotation()
  }))
  dots.forEach(dot => dot.addEventListener('click', () => {
    showSlide(Number(dot.dataset.goTo))
    startRotation()
  }))
  heroSlider.addEventListener('mouseenter', stopRotation)
  heroSlider.addEventListener('mouseleave', startRotation)
  heroSlider.addEventListener('focusin', stopRotation)
  heroSlider.addEventListener('focusout', event => {
    if (!heroSlider.contains(event.relatedTarget)) startRotation()
  })
  document.addEventListener('visibilitychange', startRotation)
  showSlide(activeSlide)
  startRotation()
}
