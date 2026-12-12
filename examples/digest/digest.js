const { normalize } = require('./normalize');

function recipients(contacts) {
  return contacts.map(normalize).map(contact => contact.name);
}

module.exports = { recipients };
