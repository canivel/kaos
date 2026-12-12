function releaseNotes(items) {
  return [...new Set(items
    .filter(item => item.status !== 'draft' && item.audience !== 'internal')
    .map(item => item.title.trim()))];
}

module.exports = { releaseNotes };
