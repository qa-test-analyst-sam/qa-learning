(() => {
  const params = new URLSearchParams(location.search)
  const certificateNo = params.get('certificate')
  const error = document.querySelector('#certificate-error')
  const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, char => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char])
  async function get(path) {
    const response = await fetch(path, { credentials: 'same-origin' })
    const result = await response.json().catch(() => ({}))
    if (!response.ok) throw new Error(result.error || 'Sign in to view this certificate.')
    return result
  }
  Promise.all([get('/api/me'), get('/api/student/certificates')]).then(([me, result]) => {
    const certificate = result.certificates.find(item => item.certificate_no === certificateNo)
    if (!certificate) throw new Error('This certificate is not available in your account.')
    document.querySelector('#certificate-student').textContent = me.account.name
    document.querySelector('#certificate-course').textContent = certificate.course_title
    document.querySelector('#certificate-number').textContent = certificate.certificate_no
    document.querySelector('#certificate-date').textContent = new Date(certificate.issued_at).toLocaleDateString()
    document.querySelector('#certificate-print').hidden = false
  }).catch(reason => { error.textContent = escapeHtml(reason.message) })
  document.querySelector('#certificate-print').addEventListener('click', () => window.print())
})()
