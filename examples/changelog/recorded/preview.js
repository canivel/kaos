const { releaseNotes } = require('./release');
const items = require('./updates.json');
console.log(JSON.stringify(releaseNotes(items), null, 2));
