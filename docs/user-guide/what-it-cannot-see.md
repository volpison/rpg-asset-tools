# What it cannot see

Names built at runtime in scripts/plugins (`"Pic" + n`), parameters of plugins whose header doesn't say
`@type file` (until you map them), and notetag conventions of third-party plugins. Those show as *Possible*
or *Unused*. Check *Unused* once before moving, and use *Keep* for anything it cannot know about. A rename
warns when the old name is also mentioned in plugins / notes / scripts, because those places are not edited
automatically.

Other limits: plugin commands written in the old MV text style (event command 356) are not parsed; the
Maps check cannot see transfers made by plugin commands; the asset list does not mark assets that are used
only by unused maps (the Maps tab reports the total).
