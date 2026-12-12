function releaseNotes(items) {
  return items.map(item => item.title.trim());
}

module.exports = { releaseNotes };
