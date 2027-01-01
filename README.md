# 다뿌셔 릴스 자동 게시
매일 14:00과 18:00(한국 시각)에 `queue.csv`에서 맨 위의 `ready` 한 줄을 @dabbusyeo_asmr 릴스로 올립니다.
- 영상 더하기: `videos`에 mp4를 넣고 `queue.csv` 맨 아래에 줄을 더해 `status`를 `ready`로 적습니다. `cover_ms`는 표지로 쓸 장면의 시각(1000분의 1초)입니다. AI로 만든 목소리가 든 영상은 `ai`에 `1`을 적습니다(인스타그램의 AI 표시가 붙습니다).
- 멈추기: Actions, 릴스 자동 게시, Disable workflow. 한 편만 빼려면 그 줄의 `status`를 `hold`로 바꿉니다.
- 열쇠: Settings, Secrets and variables, Actions의 `IG_TOKEN`. 코드나 목록에는 절대 적지 않습니다.
- 확인: Actions, 릴스 자동 게시, Run workflow에서 `check`를 고르면 올리지 않고 연결만 봅니다.
- 실패하면 다섯 번까지 다시 시도하고 `result`에 까닭을 적습니다. 같은 설명 글이 이미 올라가 있으면 다시 올리지 않습니다.
