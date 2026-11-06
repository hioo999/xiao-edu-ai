// 本地存储层：学习进度、错题、统计
// 纯前端，使用 localStorage，无需后端，符合“单独部署、纯静态”设定。
const Store = {
  KEY: 'pbl_math_g1_v1',

  _read() {
    try { return JSON.parse(localStorage.getItem(this.KEY)) || {}; }
    catch (e) { return {}; }
  },
  _write(d) { localStorage.setItem(this.KEY, JSON.stringify(d)); },

  getProgress() { return this._read().progress || {}; },

  // 进入/学过一个单元就标记
  markStudied(unitId) {
    const d = this._read();
    d.progress = d.progress || {};
    d.progress[unitId] = d.progress[unitId] || {};
    d.progress[unitId].studied = true;
    d.progress[unitId].lastTime = Date.now();
    this._write(d);
  },

  // 记录一次单元测试结果（累计正确数/总题数）
  recordQuiz(unitId, correct, total) {
    const d = this._read();
    d.progress = d.progress || {};
    d.progress[unitId] = d.progress[unitId] || {};
    const p = d.progress[unitId];
    p.quizTotal = (p.quizTotal || 0) + total;
    p.quizCorrect = (p.quizCorrect || 0) + correct;
    p.lastTime = Date.now();
    this._write(d);
  },

  // 答错自动入库（测试与小游戏通用）
  addWrong(unitId, qText, yourAns, correctAns) {
    const d = this._read();
    d.wrongs = d.wrongs || [];
    d.wrongs.push({ unitId: unitId, q: qText, yourAns: yourAns, correctAns: correctAns, time: Date.now() });
    this._write(d);
  },

  getWrongs() { return this._read().wrongs || []; },

  clearWrongs() { const d = this._read(); d.wrongs = []; this._write(d); },

  // 统计：各单元正确率 + 已学数 + 薄弱单元（学过且正确率最低）
  stats() {
    const d = this._read();
    const progress = d.progress || {};
    const units = (window.UNITS || []);
    const list = units.map(function (u) {
      const p = progress[u.id] || {};
      const total = p.quizTotal || 0;
      const correct = p.quizCorrect || 0;
      const rate = total ? Math.round((correct / total) * 100) : 0;
      return { id: u.id, name: u.name, studied: !!p.studied, total: total, correct: correct, rate: rate };
    });
    const studiedCount = list.filter(function (x) { return x.studied; }).length;
    let weak = null;
    list.forEach(function (x) {
      // 只把“做过测试”的单元纳入薄弱评选，避免只玩游戏没测试的单元被误判为 0%
      if (x.total > 0) {
        if (!weak || x.rate < weak.rate) weak = x;
      }
    });
    return {
      list: list,
      studiedCount: studiedCount,
      totalUnits: units.length,
      wrongCount: (d.wrongs || []).length,
      weak: weak
    };
  }
};

window.Store = Store;
