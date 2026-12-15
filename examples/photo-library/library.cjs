class Library {
  constructor() { this.assets = []; }
  save(photo) {
    this.assets.push(photo);
    return photo.id;
  }
  saveOnce(photo) {
    if (!this.assets.some(other => other.id === photo.id)) this.save(photo);
    return photo.id;
  }
}
module.exports = Library;
