// macOS applet compiled with osacompile -l JavaScript.
ObjC.import('Foundation');

function run() {
  const app = Application.currentApplication();
  app.includeStandardAdditions = true;
  const root = ObjC.unwrap($.NSBundle.mainBundle.objectForInfoDictionaryKey('StudyProjectRoot'));
  const quote = value => "'" + value.replace(/'/g, "'\\''") + "'";
  const launch = action => app.doShellScript(quote(root + '/scripts/launcher.sh') + ' ' + action);
  let title = 'Study Agent OS';
  try {
    title = launch('app-name');
    const state = launch('status');
    if (state !== 'stopped') {
      const answer = app.displayDialog(title + ' 서버가 이미 실행 중입니다.\n(' + state + ')', {
        withTitle: title, buttons: ['서버 종료', '재시작', '대시보드 열기'], defaultButton: '대시보드 열기'
      }).buttonReturned;
      if (answer === '대시보드 열기') { launch('open'); return; }
      launch('stop');
      if (answer === '서버 종료') {
        app.displayNotification('백엔드와 프론트엔드를 종료했습니다.', {withTitle: title});
        return;
      }
    }
    app.displayNotification('서버를 시작하는 중입니다… (최대 20초)', {withTitle: title});
    launch('start');
    launch('open');
    app.displayNotification('대시보드가 열렸습니다: ' + launch('url'), {withTitle: title});
  } catch (error) {
    if (error.errorNumber === -128) return;
    const result = app.displayDialog(String(error), {
      withTitle: title + ' 오류', buttons: ['로그 열기', '확인'], defaultButton: '확인'
    });
    if (result.buttonReturned === '로그 열기') app.doShellScript('open ' + quote(root + '/.runtime/logs'));
  }
}
