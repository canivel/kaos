function releaseNotes(items) {
  return items.map(item => item.title);
}

module.exports = { releaseNotes };
