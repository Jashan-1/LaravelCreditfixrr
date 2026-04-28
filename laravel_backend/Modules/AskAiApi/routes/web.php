<?php

use Illuminate\Support\Facades\Route;
use Modules\AskAiApi\Http\Controllers\AskAiApiController;

Route::middleware(['auth', 'verified'])->group(function () {
    Route::resource('askaiapis', AskAiApiController::class)->names('askaiapi');
});
