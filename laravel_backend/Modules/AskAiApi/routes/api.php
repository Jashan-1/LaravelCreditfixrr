<?php

use Illuminate\Support\Facades\Route;
use Modules\AskAiApi\Http\Controllers\AskAiApiController;

Route::middleware(['auth:sanctum'])->prefix('v1')->group(function () {
    Route::apiResource('askaiapis', AskAiApiController::class)->names('askaiapi');
});
