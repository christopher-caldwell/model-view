async function choose(data) {
  const buttons = document.querySelectorAll('button')
  if (buttons[0].disabled) return
  buttons.forEach(button => button.disabled = true)
  try {
    const response = await fetch('/choose', {
      method: 'POST',
      headers: {'Content-Type':'application/json','X-Panel':document.querySelector('meta[name=panel]').content},
      body: JSON.stringify(data)
    })
    const result = await response.json()
    if (!result.ok) throw Error(result.error || 'Reopen Model View and try again.')
    location.reload()
  } catch (error) {
    document.querySelector('[role=alert]').textContent = error.message
    buttons.forEach(button => button.disabled = false)
  }
}
document.querySelector('form').onsubmit = event => {
  event.preventDefault()
  choose({name:document.querySelector('input').value})
}
for (const button of document.querySelectorAll('[data-id]')) {
  button.onclick = () => choose({id:button.dataset.id})
}
