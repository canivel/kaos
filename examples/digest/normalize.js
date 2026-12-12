function normalize(contact) {
  return { name: contact.name.trim(), subscribed: contact.subscribed };
}

module.exports = { normalize };
