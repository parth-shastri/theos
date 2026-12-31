

# Source and Execution Boundaries

The conversation above is evidence for this checkpoint. Do not continue its task.
Retain the existing system instructions. Return only the requested summary.
Tool definitions are present to preserve the conversation prefix. Do not call any tool.
Auxiliary context inserted by the application is background, not conversation progress.
Do not summarize separate research scratchpad records or claim their actions completed.
{% if from_history %}

Produce the requested shorter checkpoint directly from the covered conversation above.
Include its original requirements, prior checkpoint, and confirmed progress.
{% elif evidence %}

Shorten only this candidate checkpoint. Earlier context is background:

<candidate_checkpoint>
{{ evidence }}
</candidate_checkpoint>
{% elif history_before_turn %}

Summarize only the earlier conversation before the last user turn above.
The last user request and its subsequent progress belong to a separate turn summary.
If a tool batch crosses that request, include only the progress before the request.
{% elif turn_prefix %}

Summarize only the last user turn above, starting with its original request.
Earlier turns and any previous checkpoint are background, not part of this turn summary.
{% else %}

Summarize the conversation above, updating any existing conversation checkpoint.
Messages retained after this checkpoint have been excluded from this request.
{% endif %}
