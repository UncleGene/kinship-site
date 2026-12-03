# Invite relatives to the family area

Once your site is live, add each relative’s email address to the Cloudflare Access policy. You can add several people at once. Keep the invitation list in Cloudflare or in private research files outside the project. [Set up the family login](deploying.md#2-set-up-the-family-login)

## 1. Find the page to share

Open the family area and search for your relative. Copy the link to their person page. It opens the family tree from their point of view. If you find the page in a local preview, replace the preview address with your live site’s address and keep the path.

The path starts with `/family/person/` in the site’s first language. In a second language it includes the language code, for example `/family/en/person/` when English is second.

## 2. Add the email address in Cloudflare

Go to **Zero Trust → Access controls → Policies**. Open the policy used by your family application (for example, **Family members**). Choose **Edit**, add each address under **Include → Emails**, and save. Enter individual addresses. Rules for entire email domains, groups, or everyone will cause the next deploy to stop. [Cloudflare’s policy management guide](https://developers.cloudflare.com/cloudflare-one/access-controls/policies/policy-management/)

## 3. Check that the family area still requires a login

With the [deploy settings](deploying.md#3-configure-the-deploy-command) loaded, run the dry run from the folder that holds the build. Replace `dist` if your build folder has a different name. You can use the last deployed build or a fresh build of the site.

```sh
kinship deploy dist --dry-run
```

If the dry run is refused, undo the policy change and check again before sending invitations. Once it passes, run the live check.

```sh
kinship deploy dist --check-live
```

If the live check says `not verified yet`, run it again. If it reports `UNPROTECTED:` and disconnects the site, fix the policy and deploy again. If it reports `DOMAIN STILL ATTACHED`, remove the Worker’s custom domain in the dashboard immediately. [All live check results](deploying.md#5-publish-and-check-the-live-site)

## 4. Send the invitation

Send each invitation to the address you added and ask the relative to reply once they’ve signed in. If the code doesn’t arrive, ask them to check their spam folder and confirm they entered the invited address.

### Invitation text

Send in the relative's language; for close relatives switch the Russian text to "ты".

> Здравствуйте, {имя}!
>
> Я собираю историю нашей семьи и сделал(а) для родственников закрытый сайт. Ваша страница: {ссылка}
>
> При входе сайт попросит ваш адрес электронной почты (именно этот, на который пришло письмо) и пришлёт на него код. Введите код, и страница откроется. Пароль не нужен. Если код не пришёл, проверьте папку «Спам».
>
> Пожалуйста, не пересылайте ссылку: сайт пустит только по приглашённым адресам. Если что-то неверно или вы знаете больше, просто ответьте на это письмо.

> Hello {name},
>
> I am putting together our family's history and have made a private site for relatives. Your page: {link}
>
> When you open it, the site asks for your e-mail address (the one this message was sent to) and e-mails you a code. Enter the code and the page opens. No password is needed. If the code does not arrive, check your spam folder.
>
> Please do not forward the link: the site only lets in invited addresses. If something is wrong or you know more, just reply to this message.

## Remove someone’s access

1. Remove their email address from the family application’s policy and save. This blocks future sign-ins through that address.
2. To end active sessions and free their seat, go to **Zero Trust → Team & Resources → Users**. Select the user, then choose **Action → Remove users → Remove**.

A seat is one spot on your Cloudflare plan, used when a relative first signs in. Check **Seat usage** on the **Users** page. Use **Revoke** if you only want to end active sessions. Cloudflare also lets you free seats automatically after a period of inactivity. [Cloudflare’s seat management guide](https://developers.cloudflare.com/cloudflare-one/team-and-resources/users/seat-management/)

Cloudflare offers a free Zero Trust plan for small groups. Check the plan’s user limit before sending a large batch of invitations. [Cloudflare Zero Trust plans](https://www.cloudflare.com/plans/zero-trust-services/)
