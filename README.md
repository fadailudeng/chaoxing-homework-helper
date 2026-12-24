# 学习通作业助手

[**下载 Windows 版**](https://github.com/fadailudeng/chaoxing-homework-helper/releases/latest/download/XXT-Homework-Helper.exe)　·　[版本记录](https://github.com/fadailudeng/chaoxing-homework-helper/releases)

各门课的未交作业和待互评作业都在一张表里，最早截止的排在前面。

在装有 Microsoft Edge 的 Windows 10 或 11 电脑（64 位）上，双击 `XXT-Homework-Helper.exe`，点 **登录并同步作业**。在学习通窗口登好账号，等作业列表出来就行。无需安装 Python。

![作业看板示例，使用模拟课程和作业](assets/看板预览.png)

## 查作业，交作业

- 点 **24 小时内截止** 看快到期的作业。按 `/` 可以搜作业名、课程或老师，也可以一起搜，比如 `英语 写作`。
- 点 **看题** 读这一份。想把几门课的题放在一起看，到 **题目本** 点 **读取待办题目**。题目能复制，也会存成 Markdown 文件。
- 点 **去完成** 或 **去互评** 打开对应的学习通页面。自己作答并提交后，关掉作业窗口，助手会再查一次这门课的提交状态。

## 下次打开时

先显示上次的记录。距上次同步满一小时，登录仍有效时会尝试自动更新。随时可以点 **同步作业** 手动刷新。遇到验证码，在学习通窗口完成验证后再试。

只想更新几门课，在看板底部点 **同步范围**，选好后点 **保存并同步**。以后会记住这次选择，其他课标为「上次记录」。

截止时间根据上次同步时的倒计时估算。老师改了时间、开放补交，或刚交完还显示「未交」时，请到学习通确认。

## 发给同学

**只发下载链接或 EXE 文件。** 登录信息和作业都留在本机，请勿分享数据目录。单独运行时，数据在 `%LOCALAPPDATA%\XXT-Homework-Helper`。把 EXE 放在已有的源码目录里，会沿用原来的 `data` 文件夹。

题目本里的外部网站按钮只打开网页，题目需要自己粘贴。

---

非官方工具，采用 [MIT 许可](LICENSE)。[源码运行和测试](DEVELOPMENT.md)

课程和作业接口参考了 [chaoxing-homework-checker](https://github.com/Zhanghuaimin-233/chaoxing-homework-checker) 的公开文档。
